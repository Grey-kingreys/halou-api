"""Ce fichier sert à lire et écrire les comptes Challenger, leurs codes de confirmation et leurs points."""

from datetime import datetime

from sqlalchemy import and_, delete, func, select

from app.core.constants import PointKind, RecordingStatus, VerificationChannel, Vote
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

    def _points_by_account(self, since: datetime | None):
        """Sous-requête : un compte par ligne (tous ceux qui ont au moins un téléphone), avec ses points gagnés.

        Earned points only (recording and listening): spending them on a reward (and its refund) must not move a person
        down the board. An account that earned nothing in the period is kept, with 0 point.
        """
        earned = [
            PointEntry.contributor_id == Contributor.id,
            PointEntry.kind.in_((PointKind.RECORDING, PointKind.LISTENING)),
        ]
        if since is not None:
            earned.append(PointEntry.created_at >= since)
        stmt = (
            select(
                Account.id.label("account_id"),
                Account.display_name.label("display_name"),
                Account.created_at.label("created_at"),
                func.coalesce(func.sum(PointEntry.points), 0).label("points"),
                func.max(PointEntry.created_at).label("last_at"),
            )
            .join(Contributor, Contributor.account_id == Account.id)
            .outerjoin(PointEntry, and_(*earned))
            .group_by(Account.id, Account.display_name, Account.created_at)
        )
        return stmt.subquery()

    async def top_accounts(self, since: datetime | None, limit: int) -> list[tuple[str, str | None, int]]:
        """Meilleurs comptes (id, nom affiché, points).

        Plus de points d'abord, puis celui qui y est arrivé le premier ; à 0 point, par date de création du compte.
        """
        board = self._points_by_account(since)
        stmt = (
            select(board.c.account_id, board.c.display_name, board.c.points)
            .order_by(
                board.c.points.desc(),
                func.coalesce(board.c.last_at, board.c.created_at).asc(),
                board.c.account_id.asc(),
            )
            .limit(limit)
        )
        return [(a, n, int(p)) for a, n, p in (await self.session.execute(stmt)).all()]

    async def account_rank(self, account_id: str, since: datetime | None) -> tuple[int, int] | None:
        """(rang, points) d'un compte sur la période (0 point possible), ou None s'il n'a aucun téléphone.

        Les égalités partagent le rang.
        """
        board = self._points_by_account(since)
        mine = (await self.session.execute(select(board.c.points).where(board.c.account_id == account_id))).scalar()
        if mine is None:
            return None
        ahead = (await self.session.execute(select(func.count()).where(board.c.points > mine))).scalar_one()
        return int(ahead) + 1, int(mine)

    async def pending_points_inputs(self, contributor_ids: list[str]) -> tuple[int, int]:
        """(own voices still pending, "oui" votes given on voices still pending) for these devices.

        Only "oui" votes: a listener earns points only when the voice is validated and the vote agreed,
        so a "non" vote never turns into points and must not be shown as pending.
        """
        own = select(func.count()).where(
            Recording.contributor_id.in_(contributor_ids), Recording.status == RecordingStatus.PENDING
        )
        votes = (
            select(func.count())
            .select_from(Validation)
            .join(Recording, Recording.id == Validation.recording_id)
            .where(
                Validation.contributor_id.in_(contributor_ids),
                Validation.vote == Vote.YES,
                Recording.status == RecordingStatus.PENDING,
            )
        )
        return (
            int((await self.session.execute(own)).scalar_one()),
            int((await self.session.execute(votes)).scalar_one()),
        )
