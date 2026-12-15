"""Ce fichier sert à lire et écrire les consignes, et à choisir les prochaines à enregistrer."""

from collections.abc import Sequence

from sqlalchemy import Select, func, or_, select

from app.core.constants import ContentStatus
from app.database.models.collection.prompt import Prompt
from app.database.models.collection.recording import Recording
from app.database.repositories.base import BaseRepository


class PromptRepository(BaseRepository[Prompt]):
    """Accès aux consignes."""

    model = Prompt
    label = "Consigne"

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

    async def next_tasks(self, *, language_code: str, contributor_id: str, limit: int) -> Sequence[Prompt]:
        """Consignes publiées à enregistrer : jamais deux fois par la même personne, les moins fournies d'abord.

        Une consigne qui a atteint son objectif reste proposée en dernier recours (plus de voix = mieux).
        """
        already = select(Recording.prompt_id).where(
            Recording.contributor_id == contributor_id, Recording.prompt_id.is_not(None)
        )
        stmt = (
            select(Prompt)
            .where(
                Prompt.language_code == language_code,
                Prompt.status == ContentStatus.PUBLISHED,
                Prompt.id.not_in(already),
            )
            .order_by((Prompt.recordings_count >= Prompt.target_recordings), Prompt.recordings_count, func.random())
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
