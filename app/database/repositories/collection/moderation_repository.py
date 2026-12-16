"""Ce fichier sert à lire les voix signalées et les chiffres qui révèlent les comptes et les écoutes suspects."""

from collections.abc import Sequence

from sqlalchemy import Select, and_, case, exists, func, or_, select

from app.core.constants import FlagReason, FlagStatus, RecordingStatus, Vote
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.recording import Recording, RecordingFlag, Validation
from app.database.repositories.base import BaseRepository


def _flag_exists(*conditions: object) -> object:
    return exists().where(RecordingFlag.recording_id == Recording.id, *conditions)


SPLIT_VOTES = and_(Recording.status == RecordingStatus.PENDING, Recording.votes_yes > 0, Recording.votes_no > 0)
"""Avis partagés : voix encore en attente avec au moins un « oui » et un « non »."""


class RecordingFlagRepository(BaseRepository[RecordingFlag]):
    """Accès aux signalements et aux statistiques de la modération."""

    model = RecordingFlag
    label = "Signalement"

    def flagged_query(
        self, *, status: FlagStatus, reason: FlagReason | None = None, language_code: str | None = None
    ) -> Select:
        """Voix signalées encore à traiter (`ouvert`) ou déjà traitées (`traite`).

        Les voix signalées à la main d'abord, puis les plus récentes.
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
        """Signalements de ces voix, les plus anciens d'abord."""
        if not recording_ids:
            return []
        stmt = (
            select(RecordingFlag)
            .where(RecordingFlag.recording_id.in_(recording_ids))
            .order_by(RecordingFlag.created_at, RecordingFlag.id)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def open_for(self, recording_id: str) -> Sequence[RecordingFlag]:
        """Signalements encore ouverts d'une voix."""
        stmt = select(RecordingFlag).where(
            RecordingFlag.recording_id == recording_id, RecordingFlag.status == FlagStatus.OPEN
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def has_resolved(self, recording_id: str) -> bool:
        """Indique si une décision a déjà été prise sur cette voix."""
        stmt = select(_flag_exists(RecordingFlag.status == FlagStatus.RESOLVED)).where(Recording.id == recording_id)
        return bool((await self.session.execute(stmt)).scalar())

    # ------------------------------------------------------------------ comptes suspects
    async def contributor_totals(self) -> list[tuple[str, str, int, int]]:
        """(contributeur, langue, voix, voix rejetées) de chaque contributeur, sans les voix retirées."""
        rejected = func.sum(case((Recording.status == RecordingStatus.REJECTED, 1), else_=0))
        stmt = (
            select(Recording.contributor_id, Contributor.language_code, func.count(), rejected)
            .join(Contributor, Contributor.id == Recording.contributor_id)
            .where(Recording.status != RecordingStatus.WITHDRAWN)
            .group_by(Recording.contributor_id, Contributor.language_code)
        )
        return [(cid, lang, int(n), int(r or 0)) for cid, lang, n, r in (await self.session.execute(stmt)).all()]

    async def max_recordings_per_day(self) -> dict[str, int]:
        """Plus grand nombre de voix enregistrées en un jour, par contributeur (voix retirées exclues)."""
        per_day = (
            select(Recording.contributor_id.label("cid"), func.count().label("n"))
            .where(Recording.status != RecordingStatus.WITHDRAWN)
            .group_by(Recording.contributor_id, func.date(Recording.recorded_at))
            .subquery()
        )
        stmt = select(per_day.c.cid, func.max(per_day.c.n)).group_by(per_day.c.cid)
        return {cid: int(n) for cid, n in (await self.session.execute(stmt)).all()}

    async def durations_in_order(self, contributor_ids: list[str]) -> list[tuple[str, int]]:
        """(contributeur, durée en ms) des voix de ces contributeurs, dans l'ordre où elles ont été enregistrées."""
        if not contributor_ids:
            return []
        stmt = (
            select(Recording.contributor_id, Recording.duration_ms)
            .where(Recording.contributor_id.in_(contributor_ids), Recording.status != RecordingStatus.WITHDRAWN)
            .order_by(Recording.contributor_id, Recording.recorded_at, Recording.id)
        )
        return [(cid, int(ms)) for cid, ms in (await self.session.execute(stmt)).all()]

    # ------------------------------------------------------------------ validateurs croisés
    async def yes_votes_by_pair(self, minimum: int) -> list[tuple[str, str, int]]:
        """(auditeur, auteur, nombre de « oui ») pour chaque paire qui atteint `minimum`."""
        stmt = (
            select(Validation.contributor_id, Recording.contributor_id, func.count())
            .join(Recording, Recording.id == Validation.recording_id)
            .where(Validation.vote == Vote.YES)
            .group_by(Validation.contributor_id, Recording.contributor_id)
            .having(func.count() >= minimum)
        )
        return [(listener, author, int(n)) for listener, author, n in (await self.session.execute(stmt)).all()]

    async def votes_by_listener(self, contributor_ids: list[str]) -> dict[str, int]:
        """Nombre total d'avis donnés par chacun de ces contributeurs."""
        if not contributor_ids:
            return {}
        stmt = (
            select(Validation.contributor_id, func.count())
            .where(Validation.contributor_id.in_(contributor_ids))
            .group_by(Validation.contributor_id)
        )
        return {cid: int(n) for cid, n in (await self.session.execute(stmt)).all()}

    async def languages_of(self, contributor_ids: list[str]) -> dict[str, str]:
        """Langue de chacun de ces contributeurs."""
        if not contributor_ids:
            return {}
        stmt = select(Contributor.id, Contributor.language_code).where(Contributor.id.in_(contributor_ids))
        return dict((await self.session.execute(stmt)).tuples().all())
