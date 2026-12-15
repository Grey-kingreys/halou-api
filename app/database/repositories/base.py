"""Ce fichier sert à fournir le repository générique (CRUD, pagination, filtres) dont héritent tous les repositories.

Règle : un repository ne contient que du SQL. Les règles métier (qui peut publier, quelles transitions…)
vivent dans les services.
"""

import secrets
from collections.abc import Sequence
from typing import Any, Generic, TypeVar

from sqlalchemy import Select, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import NotFoundError
from app.core.text import slugify
from app.database.base import Base


ModelT = TypeVar("ModelT", bound=Base)


class BaseRepository(Generic[ModelT]):
    """Opérations CRUD communes pour le modèle déclaré dans l'attribut `model`."""

    model: type[ModelT]
    #: Libellé utilisé dans les messages d'erreur (« Consigne introuvable. »)
    label: str = "Ressource"

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le repository.

        Args:
            session: session de base de données utilisée pour toutes les requêtes.
        """
        self.session = session

    # ------------------------------------------------------------------ lecture
    async def get(self, entity_id: Any) -> ModelT | None:
        """Renvoie une entité par sa clé primaire.

        Args:
            entity_id: valeur de la clé primaire.

        Returns:
            L'entité, ou None si elle n'existe pas.
        """
        return await self.session.get(self.model, entity_id)

    async def get_or_404(self, entity_id: Any) -> ModelT:
        """Renvoie une entité par sa clé primaire ou signale son absence.

        Args:
            entity_id: valeur de la clé primaire.

        Returns:
            L'entité trouvée.

        Raises:
            NotFoundError: aucune entité ne correspond (HTTP 404).
        """
        entity = await self.get(entity_id)
        if entity is None:
            raise NotFoundError(f"{self.label} introuvable.", details={"id": str(entity_id)})
        return entity

    def _apply_filters(self, stmt: Select, filters: dict[str, Any]) -> Select:
        """Ajoute une clause d'égalité (ou d'appartenance pour une liste) par filtre non nul.

        Args:
            stmt: requête à compléter.
            filters: filtres {colonne: valeur}; les colonnes inconnues sont ignorées.

        Returns:
            La requête filtrée.
        """
        for field, value in filters.items():
            if value is None:
                continue
            column = getattr(self.model, field, None)
            if column is None:
                continue
            stmt = (
                stmt.where(column.in_(value)) if isinstance(value, list | tuple | set) else stmt.where(column == value)
            )
        return stmt

    async def list(self, *, offset: int = 0, limit: int = 50, order_by: Any = None, **filters: Any) -> Sequence[ModelT]:
        """Liste paginée et filtrée des entités.

        Args:
            offset: nombre d'entités à sauter.
            limit: nombre maximal d'entités renvoyées.
            order_by: critère de tri SQLAlchemy (ou tuple de critères).
            **filters: filtres d'égalité {colonne: valeur}.

        Returns:
            Les entités de la page.
        """
        stmt = self._apply_filters(select(self.model), filters)
        if order_by is not None:
            stmt = stmt.order_by(*order_by) if isinstance(order_by, tuple) else stmt.order_by(order_by)
        result = await self.session.execute(stmt.offset(offset).limit(limit))
        return result.unique().scalars().all()

    async def count(self, **filters: Any) -> int:
        """Compte les entités correspondant aux filtres (pagination).

        Args:
            **filters: filtres d'égalité {colonne: valeur}.

        Returns:
            Le nombre d'entités.
        """
        stmt = self._apply_filters(select(func.count()).select_from(self.model), filters)
        return int((await self.session.execute(stmt)).scalar_one())

    @staticmethod
    def like_pattern(text: str) -> str:
        """Motif « contient » pour ilike, avec %, _ et \\ échappés (à utiliser avec escape="\\").

        Args:
            text: texte saisi par l'utilisateur.

        Returns:
            Le motif, ex. « 100% » → « %100\\%% ».
        """
        escaped = text.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        return f"%{escaped}%"

    async def paginate(self, stmt: Select, *, offset: int, limit: int) -> tuple[Sequence[ModelT], int]:
        """Exécute une requête construite par un repository enfant, avec son total.

        Args:
            stmt: requête `select(Model)` déjà filtrée et triée.
            offset: nombre d'entités à sauter.
            limit: nombre maximal d'entités.

        Returns:
            (entités de la page, total sans pagination).
        """
        total_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
        total = int((await self.session.execute(total_stmt)).scalar_one())
        items = (await self.session.execute(stmt.offset(offset).limit(limit))).unique().scalars().all()
        return items, total

    async def paginate_count(self, stmt: Select) -> int:
        """Total d'une requête construite par un repository enfant (sans pagination).

        Args:
            stmt: requête filtrée.

        Returns:
            Le nombre de lignes.
        """
        total_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
        return int((await self.session.execute(total_stmt)).scalar_one())

    # ---------------------------------------------------------------- écriture
    async def create(self, **data: Any) -> ModelT:
        """Crée et enregistre (flush) une entité.

        Args:
            **data: valeurs des colonnes.

        Returns:
            L'entité créée.
        """
        entity = self.model(**data)
        self.session.add(entity)
        await self.session.flush()
        return entity

    async def update(self, entity: ModelT, **changes: Any) -> ModelT:
        """Applique des modifications partielles.

        Les valeurs absentes ne sont pas transmises : appeler avec `payload.model_dump(exclude_unset=True)`
        pour qu'un champ explicitement mis à null soit bien vidé.

        Args:
            entity: entité à modifier.
            **changes: nouvelles valeurs {attribut: valeur}.

        Returns:
            L'entité modifiée.
        """
        for field, value in changes.items():
            if hasattr(entity, field):
                setattr(entity, field, value)
        await self.session.flush()
        return entity

    async def delete(self, entity: ModelT) -> None:
        """Supprime définitivement une entité.

        Args:
            entity: entité à supprimer.
        """
        await self.session.delete(entity)
        await self.session.flush()


class SluggedRepository(BaseRepository[ModelT]):
    """Repository des contenus publiés : recherche par slug et génération de slugs uniques."""

    async def get_by_slug(self, slug: str) -> ModelT | None:
        """Recherche un contenu par son slug.

        Args:
            slug: identifiant d'URL.

        Returns:
            Le contenu, ou None.
        """
        stmt = select(self.model).where(self.model.slug == slug)  # type: ignore[attr-defined]
        return (await self.session.execute(stmt)).unique().scalar_one_or_none()

    async def create_with_unique_slug(self, slug_source: str, /, **data: Any) -> ModelT:
        """Crée un contenu avec un slug libre, même si deux créations simultanées visent le même titre.

        `unique_slug` lit les slugs existants : deux requêtes concurrentes peuvent choisir le même et la
        seconde violerait la contrainte d'unicité (500). On réessaie alors dans un point de sauvegarde, avec
        le slug suivant, puis avec un suffixe aléatoire.

        Args:
            slug_source: titre source du slug.
            **data: autres colonnes.

        Returns:
            Le contenu créé.

        Raises:
            IntegrityError: autre contrainte violée, ou slug toujours pris après 5 essais.
        """
        for attempt in range(5):
            slug = await self.unique_slug(slug_source)
            if attempt >= 2:
                slug = f"{slug}-{secrets.token_hex(2)}"
            try:
                async with self.session.begin_nested():
                    return await self.create(**data, slug=slug)
            except IntegrityError as exc:
                if "slug" not in str(exc.orig) or attempt == 4:
                    raise
        raise AssertionError("inaccessible")  # pragma: no cover

    async def unique_slug(self, title: str, exclude_id: Any = None) -> str:
        """Construit un slug libre à partir d'un titre (suffixe -2, -3… en cas de doublon).

        Args:
            title: titre source.
            exclude_id: identifiant du contenu modifié (son propre slug n'est pas un doublon).

        Returns:
            Le slug disponible.
        """
        base = slugify(title)
        stmt = select(self.model.slug).where(self.model.slug.like(f"{base}%"))  # type: ignore[attr-defined]
        if exclude_id is not None:
            stmt = stmt.where(self.model.id != exclude_id)  # type: ignore[attr-defined]
        taken = set((await self.session.execute(stmt)).scalars().all())
        if base not in taken:
            return base
        index = 2
        while f"{base}-{index}" in taken:
            index += 1
        return f"{base}-{index}"
