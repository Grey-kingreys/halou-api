"""Read and write collaborator campaigns, and add up the voices that count for them."""

from collections.abc import Sequence
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import Select, case, func, select

from app.core.constants import CampaignStatus, FlagStatus, RecordingStatus
from app.database.models.collection.campaign import Campaign
from app.database.models.collection.prompt import Prompt
from app.database.models.collection.recording import Recording, RecordingFlag
from app.database.repositories.base import BaseRepository


def _midnight(day: date) -> datetime:
    """Start of a day in UTC (Conakry time is UTC all year)."""
    return datetime.combine(day, time.min, tzinfo=UTC)


class CampaignRepository(BaseRepository[Campaign]):
    """Access to campaigns."""

    model = Campaign
    label = "Campagne"

    def owner_query(self, user_id: str) -> Select:
        """Campaigns created by one collaborator, the latest first."""
        return select(Campaign).where(Campaign.created_by_id == user_id).order_by(Campaign.created_at.desc())

    def admin_query(self, status: CampaignStatus | None) -> Select:
        """Every campaign: the oldest submitted first (handled in order), otherwise the latest first."""
        stmt = select(Campaign)
        if status is not None:
            stmt = stmt.where(Campaign.status == status)
        if status == CampaignStatus.SUBMITTED:
            return stmt.order_by(Campaign.updated_at, Campaign.id)
        return stmt.order_by(Campaign.created_at.desc(), Campaign.id)

    async def get_for_update(self, campaign_id: str) -> Campaign | None:
        """Campaign locked until the end of the transaction (its status is about to change)."""
        stmt = select(Campaign).where(Campaign.id == campaign_id).with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def linked_missions(self, campaign_id: str) -> int:
        """Number of missions linked to a campaign."""
        stmt = select(func.count()).select_from(Prompt).where(Prompt.campaign_id == campaign_id)
        return int((await self.session.execute(stmt)).scalar_one())

    def _scope(self, campaign: Campaign, linked: bool) -> list[Any]:
        """Conditions on the voices that count for a campaign.

        Voices of its linked missions when it has some, otherwise voices of its language and theme; in both cases
        received between its start and end dates, withdrawn ones left out.
        """
        prompts = (
            select(Prompt.id).where(Prompt.campaign_id == campaign.id)
            if linked
            else select(Prompt.id).where(Prompt.language_code == campaign.language_code, Prompt.theme == campaign.theme)
        )
        return [
            Recording.language_code == campaign.language_code,
            Recording.status != RecordingStatus.WITHDRAWN,
            Recording.prompt_id.in_(prompts),
            Recording.created_at >= _midnight(campaign.starts_on),
            Recording.created_at < _midnight(campaign.ends_on + timedelta(days=1)),
        ]

    async def totals(self, campaign: Campaign, linked: bool) -> tuple[int, int]:
        """(milliseconds collected, milliseconds validated) of the voices that count for a campaign."""
        validated = case((Recording.status == RecordingStatus.VALIDATED, Recording.duration_ms), else_=0)
        stmt = select(func.coalesce(func.sum(Recording.duration_ms), 0), func.coalesce(func.sum(validated), 0)).where(
            *self._scope(campaign, linked)
        )
        recorded, valid = (await self.session.execute(stmt)).one()
        return int(recorded), int(valid)

    async def daily_totals(self, campaign: Campaign, linked: bool, since: date) -> dict[str, tuple[int, int]]:
        """Per day (YYYY-MM-DD, UTC) from `since`: (milliseconds collected, milliseconds validated)."""
        # Day in UTC whatever the database session time zone (SQLite stores naive UTC values).
        created_at = (
            func.timezone("UTC", Recording.created_at)
            if self.session.get_bind().dialect.name == "postgresql"
            else Recording.created_at
        )
        day = func.date(created_at)
        validated = case((Recording.status == RecordingStatus.VALIDATED, Recording.duration_ms), else_=0)
        stmt = (
            select(day, func.coalesce(func.sum(Recording.duration_ms), 0), func.coalesce(func.sum(validated), 0))
            .where(*self._scope(campaign, linked), Recording.created_at >= _midnight(since))
            .group_by(day)
        )
        rows = (await self.session.execute(stmt)).all()
        # SQLite returns text, PostgreSQL a date
        return {str(value)[:10]: (int(recorded), int(valid)) for value, recorded, valid in rows}

    @staticmethod
    def _listenable() -> list[Any]:
        """Conditions of a voice that can be offered as a sample: validated, audio kept, no open flag."""
        flagged = select(RecordingFlag.recording_id).where(RecordingFlag.status == FlagStatus.OPEN)
        return [
            Recording.status == RecordingStatus.VALIDATED,
            Recording.audio_path.is_not(None),
            Recording.id.not_in(flagged),
        ]

    async def validated_samples(self, language_code: str, theme: str | None, limit: int) -> Sequence[Recording]:
        """A few listenable voices of a language (and theme), picked at random."""
        stmt = select(Recording).where(Recording.language_code == language_code, *self._listenable())
        if theme is not None:
            stmt = stmt.join(Prompt, Prompt.id == Recording.prompt_id).where(Prompt.theme == theme)
        stmt = stmt.order_by(func.random()).limit(limit)
        return (await self.session.execute(stmt)).unique().scalars().all()

    async def get_validated_sample(self, recording_id: str) -> Recording | None:
        """A listenable voice (validated, audio kept, no open flag), or None."""
        stmt = select(Recording).where(Recording.id == recording_id, *self._listenable())
        return (await self.session.execute(stmt)).unique().scalar_one_or_none()
