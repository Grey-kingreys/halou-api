"""Ce fichier sert à lire et écrire le journal des points et les codes de confirmation."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import and_, delete, func, or_, select, update

from app.core.constants import RewardStatus
from app.database.models.collection.recording import Recording
from app.database.models.collection.reward import RewardEvent, VerificationCode
from app.database.repositories.base import BaseRepository


class RewardRepository(BaseRepository[RewardEvent]):
    """Accès au journal des points."""

    model = RewardEvent
    label = "Points"

    async def for_recording(self, recording_id: str) -> Sequence[RewardEvent]:
        """Points liés à une voix (auteur, série, auditeurs)."""
        stmt = select(RewardEvent).where(RewardEvent.recording_id == recording_id)
        return (await self.session.execute(stmt)).scalars().all()

    async def totals(self, contributor_id: str) -> dict[str, int]:
        """Points par état pour un contributeur."""
        stmt = (
            select(RewardEvent.status, func.coalesce(func.sum(RewardEvent.points), 0))
            .where(RewardEvent.contributor_id == contributor_id)
            .group_by(RewardEvent.status)
        )
        return {status: int(points) for status, points in (await self.session.execute(stmt)).all()}

    async def recent(self, contributor_id: str, limit: int = 20) -> Sequence[RewardEvent]:
        """Derniers mouvements de points."""
        stmt = (
            select(RewardEvent)
            .where(RewardEvent.contributor_id == contributor_id)
            .order_by(RewardEvent.created_at.desc(), RewardEvent.id.desc())
            .limit(limit)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def recorded_days(self, contributor_id: str, since: datetime) -> Sequence[datetime]:
        """Heures (téléphone) des voix d'un contributeur depuis une date, pour calculer la série."""
        stmt = select(Recording.recorded_at).where(
            Recording.contributor_id == contributor_id, Recording.recorded_at >= since
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def cancel_for(self, *, contributor_id: str, recording_ids: list[str], now: datetime) -> None:
        """Retrait du consentement : annule tous les points liés à ses voix, et ses points encore en attente."""
        await self.session.execute(
            update(RewardEvent)
            .where(
                or_(
                    RewardEvent.recording_id.in_(recording_ids),
                    and_(RewardEvent.contributor_id == contributor_id, RewardEvent.status == RewardStatus.PENDING),
                )
            )
            .values(status=RewardStatus.CANCELLED, decided_at=now)
        )

    async def delete_for(self, *, recording_id: str, contributor_id: str, kind: str) -> None:
        """Supprime un mouvement (vote retiré lors d'une fusion de comptes)."""
        await self.session.execute(
            delete(RewardEvent).where(
                RewardEvent.recording_id == recording_id,
                RewardEvent.contributor_id == contributor_id,
                RewardEvent.kind == kind,
            )
        )


class VerificationCodeRepository(BaseRepository[VerificationCode]):
    """Accès aux codes de confirmation."""

    model = VerificationCode
    label = "Code"

    async def count_since(
        self, *, since: datetime, contributor_id: str | None = None, destination: str | None = None
    ) -> int:
        """Codes envoyés depuis une date, pour un téléphone ou un destinataire (limite d'envoi)."""
        stmt = select(func.count()).where(VerificationCode.created_at >= since)
        if contributor_id:
            stmt = stmt.where(VerificationCode.contributor_id == contributor_id)
        if destination:
            stmt = stmt.where(VerificationCode.destination == destination)
        return int((await self.session.execute(stmt)).scalar_one())
