"""Read flagged voices and the figures that reveal suspicious accounts and listening."""

from collections.abc import Sequence

from sqlalchemy import Select, and_, case, exists, func, or_, select

from app.core.constants import FlagReason, FlagStatus, RecordingStatus, Vote
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.recording import Recording, RecordingFlag, Validation
from app.database.repositories.base import BaseRepository


def _flag_exists(*conditions: object) -> object:
    return exists().where(RecordingFlag.recording_id == Recording.id, *conditions)


SPLIT_VOTES = and_(Recording.status == RecordingStatus.PENDING, Recording.votes_yes > 0, Recording.votes_no > 0)
"""Split votes: a voice still pending with at least one "yes" and one "no"."""


class RecordingFlagRepository(BaseRepository[RecordingFlag]):
    """Access to flags and moderation statistics."""

    model = RecordingFlag
    label = "Signalement"

    def flagged_query(
        self, *, status: FlagStatus, reason: FlagReason | None = None, language_code: str | None = None
    ) -> Select:
        """Flagged voices still to resolve (`ouvert`) or already resolved (`traite`).

        Voices flagged by hand first, then the most recent ones.
        """
        open_flag = _flag_exists(RecordingFlag.status == FlagStatus.OPEN)
        resolved_flag = _flag_exists(RecordingFlag.status == FlagStatus.RESOLVED)
        if status == FlagStatus.OPEN:
            condition = and_(
                Recording.status != RecordingStatus.WITHDRAWN, or_(open_flag, and_(SPLIT_VOTES, ~resolved_flag))
            )
        else:
            condition = and_(resolved_flag, ~open_flag)
        stmt = select(Recording).where(condition)
        if reason == FlagReason.MANUAL:
            stmt = stmt.where(_flag_exists(RecordingFlag.source == FlagReason.MANUAL))
        elif reason == FlagReason.SPLIT_VOTES:
            split = SPLIT_VOTES
            if status == FlagStatus.RESOLVED:
                # Already decided as a voice with split votes (a removed voice is no longer pending)
                split = or_(SPLIT_VOTES, _flag_exists(RecordingFlag.source == FlagReason.SPLIT_VOTES))
            stmt = stmt.where(split)
        if language_code:
            stmt = stmt.where(Recording.language_code == language_code)
        # Voices flagged by hand come first: someone already asked for a decision
        return stmt.order_by(case((open_flag, 0), else_=1), Recording.received_at.desc())

    async def for_recordings(self, recording_ids: list[str]) -> Sequence[RecordingFlag]:
        """Flags of these voices, oldest first."""
        if not recording_ids:
            return []
        stmt = (
            select(RecordingFlag)
            .where(RecordingFlag.recording_id.in_(recording_ids))
            .order_by(RecordingFlag.created_at, RecordingFlag.id)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def open_for(self, recording_id: str) -> Sequence[RecordingFlag]:
        """Flags of a voice that are still open."""
        stmt = select(RecordingFlag).where(
            RecordingFlag.recording_id == recording_id, RecordingFlag.status == FlagStatus.OPEN
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def has_resolved(self, recording_id: str) -> bool:
        """Tell whether a decision was already made on this voice."""
        stmt = select(_flag_exists(RecordingFlag.status == FlagStatus.RESOLVED)).where(Recording.id == recording_id)
        return bool((await self.session.execute(stmt)).scalar())

    # ------------------------------------------------------------------ suspicious accounts
    async def contributor_totals(self) -> list[tuple[str, str, int, int]]:
        """(contributor, language, voices, rejected voices) for each contributor, withdrawn voices excluded."""
        rejected = func.sum(case((Recording.status == RecordingStatus.REJECTED, 1), else_=0))
        stmt = (
            select(Recording.contributor_id, Contributor.language_code, func.count(), rejected)
            .join(Contributor, Contributor.id == Recording.contributor_id)
            .where(Recording.status != RecordingStatus.WITHDRAWN)
            .group_by(Recording.contributor_id, Contributor.language_code)
        )
        return [(cid, lang, int(n), int(r or 0)) for cid, lang, n, r in (await self.session.execute(stmt)).all()]

    async def max_recordings_per_day(self) -> dict[str, int]:
        """Highest number of voices recorded in one day, per contributor (withdrawn voices excluded)."""
        per_day = (
            select(Recording.contributor_id.label("cid"), func.count().label("n"))
            .where(Recording.status != RecordingStatus.WITHDRAWN)
            .group_by(Recording.contributor_id, func.date(Recording.recorded_at))
            .subquery()
        )
        stmt = select(per_day.c.cid, func.max(per_day.c.n)).group_by(per_day.c.cid)
        return {cid: int(n) for cid, n in (await self.session.execute(stmt)).all()}

    async def durations_in_order(self, contributor_ids: list[str]) -> list[tuple[str, int]]:
        """(contributor, length in ms) of these contributors' voices, in the order they were recorded."""
        if not contributor_ids:
            return []
        stmt = (
            select(Recording.contributor_id, Recording.duration_ms)
            .where(Recording.contributor_id.in_(contributor_ids), Recording.status != RecordingStatus.WITHDRAWN)
            .order_by(Recording.contributor_id, Recording.recorded_at, Recording.id)
        )
        return [(cid, int(ms)) for cid, ms in (await self.session.execute(stmt)).all()]

    # ------------------------------------------------------------------ cross validators
    async def yes_votes_by_pair(self, minimum: int) -> list[tuple[str, str, int]]:
        """(listener, author, number of "yes" votes) for each pair that reaches `minimum`."""
        stmt = (
            select(Validation.contributor_id, Recording.contributor_id, func.count())
            .join(Recording, Recording.id == Validation.recording_id)
            .where(Validation.vote == Vote.YES)
            .group_by(Validation.contributor_id, Recording.contributor_id)
            .having(func.count() >= minimum)
        )
        return [(listener, author, int(n)) for listener, author, n in (await self.session.execute(stmt)).all()]

    async def votes_by_listener(self, contributor_ids: list[str]) -> dict[str, int]:
        """Total number of votes given by each of these contributors."""
        if not contributor_ids:
            return {}
        stmt = (
            select(Validation.contributor_id, func.count())
            .where(Validation.contributor_id.in_(contributor_ids))
            .group_by(Validation.contributor_id)
        )
        return {cid: int(n) for cid, n in (await self.session.execute(stmt)).all()}

    async def languages_of(self, contributor_ids: list[str]) -> dict[str, str]:
        """Language of each of these contributors."""
        if not contributor_ids:
            return {}
        stmt = select(Contributor.id, Contributor.language_code).where(Contributor.id.in_(contributor_ids))
        return dict((await self.session.execute(stmt)).tuples().all())
