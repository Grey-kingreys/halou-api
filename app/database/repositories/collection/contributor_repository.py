"""Ce fichier sert à lire et écrire les contributeurs."""

from sqlalchemy import Select, func, select

from app.database.models.collection.contributor import Contributor
from app.database.models.collection.recording import Recording
from app.database.repositories.base import BaseRepository


class ContributorRepository(BaseRepository[Contributor]):
    """Accès aux contributeurs."""

    model = Contributor
    label = "Contributeur"

    async def get_by_token_hash(self, token_hash: str) -> Contributor | None:
        """Contributeur actif correspondant à l'empreinte d'un jeton d'appareil."""
        stmt = select(Contributor).where(Contributor.token_hash == token_hash, Contributor.is_active.is_(True))
        return (await self.session.execute(stmt)).scalar_one_or_none()

    def admin_query(
        self, *, language_code: str | None, gender: str | None, age_range: str | None, region: str | None
    ) -> Select:
        """Requête filtrée du back-office, avec le nombre d'enregistrements de chacun."""
        count = (
            select(func.count())
            .where(Recording.contributor_id == Contributor.id)
            .correlate(Contributor)
            .scalar_subquery()
        )
        stmt = select(Contributor, count.label("recordings_count"))
        stmt = self._apply_filters(
            stmt, {"language_code": language_code, "gender": gender, "age_range": age_range, "region": region}
        )
        return stmt.order_by(Contributor.created_at.desc())

    async def count_by_language(self) -> dict[str, int]:
        """Contributeurs actifs par langue."""
        stmt = (
            select(Contributor.language_code, func.count())
            .where(Contributor.is_active.is_(True))
            .group_by(Contributor.language_code)
        )
        return {code: int(n) for code, n in (await self.session.execute(stmt)).all()}
