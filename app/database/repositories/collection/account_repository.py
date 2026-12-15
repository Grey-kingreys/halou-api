"""Ce fichier sert à lire et écrire les comptes Challenger, leurs codes de confirmation et leurs points."""

from datetime import datetime

from sqlalchemy import delete, func, select

from app.core.constants import VerificationChannel
from app.database.models.collection.account import Account, PointEntry, VerificationCode
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.recording import Recording, Validation
from app.database.repositories.base import BaseRepository


class AccountRepository(BaseRepository[Account]):
    """Accès aux comptes Challenger."""

    model = Account
    label = "Compte"

    async def get_by_target(self, channel: VerificationChannel, target: str) -> Account | None:
        """Compte qui possède ce numéro (canal sms) ou cette email."""
        column = Account.phone if channel == VerificationChannel.SMS else Account.email
        return (await self.session.execute(select(Account).where(column == target))).scalar_one_or_none()

    async def contributor_ids(self, account_id: str) -> list[str]:
        """Téléphones (contributeurs) rattachés au compte."""
        stmt = select(Contributor.id).where(Contributor.account_id == account_id)
        return list((await self.session.execute(stmt)).scalars().all())


class VerificationCodeRepository(BaseRepository[VerificationCode]):
    """Accès aux codes de confirmation."""

    model = VerificationCode
    label = "Code"

    async def latest_open(
        self, contributor_id: str, channel: VerificationChannel, target: str
    ) -> VerificationCode | None:
        """Dernier code non utilisé demandé par ce téléphone pour cette cible."""
        stmt = (
            select(VerificationCode)
            .where(
                VerificationCode.contributor_id == contributor_id,
                VerificationCode.channel == channel,
                VerificationCode.target == target,
                VerificationCode.consumed_at.is_(None),
            )
            .order_by(VerificationCode.created_at.desc())
            .limit(1)
        )
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def count_since(self, target: str, since: datetime) -> int:
        """Nombre de codes demandés pour cette cible depuis `since`, par n'importe quel téléphone."""
        stmt = select(func.count()).where(VerificationCode.target == target, VerificationCode.created_at >= since)
        return int((await self.session.execute(stmt)).scalar_one())

    async def delete_for_contributor(self, contributor_id: str) -> None:
        """Supprime tous les codes d'un téléphone (retrait du consentement)."""
        await self.session.execute(delete(VerificationCode).where(VerificationCode.contributor_id == contributor_id))


class PointRepository(BaseRepository[PointEntry]):
    """Accès aux lignes de points et aux dates de contribution."""

    model = PointEntry
    label = "Points"

    async def credited(self, recording_id: str) -> set[tuple[str, str]]:
        """Couples (contributeur, origine) déjà crédités pour cette voix."""
        stmt = select(PointEntry.contributor_id, PointEntry.kind).where(PointEntry.recording_id == recording_id)
        return {(c, k) for c, k in (await self.session.execute(stmt)).all()}

    async def total(self, contributor_ids: list[str]) -> int:
        """Somme des points de ces téléphones."""
        stmt = select(func.coalesce(func.sum(PointEntry.points), 0)).where(
            PointEntry.contributor_id.in_(contributor_ids)
        )
        return int((await self.session.execute(stmt)).scalar_one())

    async def contribution_times(self, contributor_ids: list[str], since: datetime) -> list[datetime]:
        """Heures des voix envoyées et des avis donnés depuis `since` (la série de jours s'en déduit)."""
        recorded = select(Recording.received_at).where(
            Recording.contributor_id.in_(contributor_ids), Recording.received_at >= since
        )
        voted = select(Validation.created_at).where(
            Validation.contributor_id.in_(contributor_ids), Validation.created_at >= since
        )
        rows = await self.session.execute(recorded.union_all(voted))
        return [row[0] for row in rows.all()]
