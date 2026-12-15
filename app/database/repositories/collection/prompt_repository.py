"""Ce fichier sert à lire et écrire les missions, et à choisir celles à confier à un contributeur."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import Float, Select, and_, cast, exists, func, literal, or_, select

from app.core.constants import ContentStatus
from app.database.models.collection.assignment import Assignment
from app.database.models.collection.prompt import Prompt, PromptAudio
from app.database.models.collection.recording import Recording
from app.database.repositories.base import BaseRepository


class PromptRepository(BaseRepository[Prompt]):
    """Accès aux missions."""

    model = Prompt
    label = "Mission"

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
        stmt = self._apply_filters(select(Prompt), {"kind": kind, "theme": theme, "status": status})
        if language_code:
            stmt = stmt.where(
                exists().where(PromptAudio.prompt_id == Prompt.id, PromptAudio.language_code == language_code)
            )
        if search:
            pattern = self.like_pattern(search)
            native = exists().where(
                PromptAudio.prompt_id == Prompt.id, PromptAudio.text_native.ilike(pattern, escape="\\")
            )
            stmt = stmt.where(or_(Prompt.text_fr.ilike(pattern, escape="\\"), native))
        return stmt.order_by(Prompt.created_at.desc())

    async def pick_for(
        self,
        *,
        language_code: str,
        contributor_id: str,
        gender: str | None,
        region: str | None,
        now: datetime,
        limit: int,
    ) -> Sequence[Prompt]:
        """Choisit les missions à confier (API-01, API-02, API-04).

        - publiée et disponible dans la langue ;
        - jamais déjà confiée ni enregistrée par cette personne dans cette langue ;
        - places restantes : voix reçues + réservations en cours < quota ;
        - d'abord les missions les moins couvertes, puis celles où le genre et la région de la personne sont les
          moins représentés, puis au hasard (deux téléphones ne reçoivent pas le même lot).
        """
        reserved = (
            select(func.count())
            .where(
                Assignment.prompt_id == Prompt.id,
                Assignment.language_code == language_code,
                Assignment.completed_at.is_(None),
                Assignment.expires_at > now,
            )
            .correlate(Prompt)
            .scalar_subquery()
        )
        already_assigned = exists().where(
            Assignment.prompt_id == Prompt.id,
            Assignment.language_code == language_code,
            Assignment.contributor_id == contributor_id,
        )
        already_recorded = exists().where(
            Recording.prompt_id == Prompt.id,
            Recording.language_code == language_code,
            Recording.contributor_id == contributor_id,
        )
        taken = PromptAudio.recordings_count + reserved
        coverage = cast(taken, Float) / Prompt.quota

        def same(column, value):
            if value is None:
                return literal(0)
            return (
                select(func.count())
                .where(Recording.prompt_id == Prompt.id, Recording.language_code == language_code, column == value)
                .correlate(Prompt)
                .scalar_subquery()
            )

        demographic_gap = same(Recording.speaker_gender, gender) + same(Recording.speaker_region, region)
        stmt = (
            select(Prompt)
            .join(PromptAudio, and_(PromptAudio.prompt_id == Prompt.id, PromptAudio.language_code == language_code))
            .where(
                Prompt.status == ContentStatus.PUBLISHED,
                ~already_assigned,
                ~already_recorded,
                taken < Prompt.quota,
            )
            .order_by(coverage, demographic_gap, func.random())
            .limit(limit)
        )
        return (await self.session.execute(stmt)).unique().scalars().all()

    async def get_audio(self, prompt_id: str, language_code: str) -> PromptAudio | None:
        """Consigne d'une mission dans une langue."""
        stmt = select(PromptAudio).where(PromptAudio.prompt_id == prompt_id, PromptAudio.language_code == language_code)
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def count_published(self) -> dict[str, int]:
        """Missions publiées disponibles dans chaque langue."""
        stmt = (
            select(PromptAudio.language_code, func.count())
            .join(Prompt, Prompt.id == PromptAudio.prompt_id)
            .where(Prompt.status == ContentStatus.PUBLISHED)
            .group_by(PromptAudio.language_code)
        )
        return {code: int(n) for code, n in (await self.session.execute(stmt)).all()}

    async def total_recordings(self, prompt_id: str) -> int:
        """Voix reçues pour une mission, toutes langues."""
        stmt = select(func.coalesce(func.sum(PromptAudio.recordings_count), 0)).where(
            PromptAudio.prompt_id == prompt_id
        )
        return int((await self.session.execute(stmt)).scalar_one())
