"""Ce fichier sert à lire et écrire les consignes, et à choisir les prochaines à enregistrer."""

from collections.abc import Sequence
from typing import Any

from sqlalchemy import Select, func, or_, select

from app.core.constants import MISSION_FREED_BY, ContentStatus
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.prompt import Prompt
from app.database.models.collection.recording import Recording
from app.database.repositories.base import BaseRepository
from app.database.repositories.collection.person import same_person


class PromptRepository(BaseRepository[Prompt]):
    """Accès aux consignes."""

    model = Prompt
    label = "Consigne"

    async def create(self, **data: Any) -> Prompt:
        """Crée une consigne et charge son compteur calculé (sinon sa lecture ferait une requête hors contexte async)."""
        prompt = await super().create(**data)
        await self.session.refresh(prompt, ["validated_count"])
        return prompt

    async def update(self, entity: Prompt, **changes: Any) -> Prompt:
        """Modifie une consigne et recharge son compteur calculé (périmé après l'écriture)."""
        prompt = await super().update(entity, **changes)
        await self.session.refresh(prompt, ["validated_count"])
        return prompt

    def admin_query(
        self,
        *,
        language_code: str | None = None,
        kind: str | None = None,
        theme: str | None = None,
        status: str | None = None,
        search: str | None = None,
    ) -> Select:
        """Requête filtrée du back-office (les plus récentes d'abord)."""
        stmt = self._apply_filters(
            select(Prompt), {"language_code": language_code, "kind": kind, "theme": theme, "status": status}
        )
        if search:
            pattern = self.like_pattern(search)
            stmt = stmt.where(
                or_(Prompt.text_fr.ilike(pattern, escape="\\"), Prompt.text_native.ilike(pattern, escape="\\"))
            )
        return stmt.order_by(Prompt.created_at.desc())

    async def next_tasks(self, *, language_code: str, contributor: Contributor, limit: int) -> Sequence[Prompt]:
        """Consignes publiées à enregistrer : jamais deux fois par la même personne (le compte et tous ses téléphones), les moins fournies d'abord.

        L'objectif se compte en voix validées (D45) : une consigne dont l'objectif est atteint reste proposée en
        dernier recours (plus de voix = mieux). Une voix reçue mais pas encore validée ne compte pas.
        """
        # A voice rejected by the votes or removed by a moderator frees the mission again: the person may retry.
        already = select(Recording.prompt_id).where(
            same_person(Recording.contributor_id, contributor),
            Recording.prompt_id.is_not(None),
            Recording.status.not_in(MISSION_FREED_BY),
        )
        stmt = (
            select(Prompt)
            .where(
                Prompt.language_code == language_code,
                Prompt.status == ContentStatus.PUBLISHED,
                Prompt.id.not_in(already),
            )
            .order_by(
                (Prompt.validated_count >= Prompt.target_recordings),
                Prompt.validated_count,
                Prompt.recordings_count,
                func.random(),
            )
            .limit(limit)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def count_published(self) -> dict[str, int]:
        """Nombre de consignes publiées par langue."""
        stmt = (
            select(Prompt.language_code, func.count())
            .where(Prompt.status == ContentStatus.PUBLISHED)
            .group_by(Prompt.language_code)
        )
        return {code: int(n) for code, n in (await self.session.execute(stmt)).all()}
