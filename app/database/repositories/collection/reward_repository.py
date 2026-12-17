"""Read and write reward offers and point exchange requests."""

from collections.abc import Sequence

from sqlalchemy import Select, func, select

from app.core.constants import RedemptionStatus
from app.database.models.collection.account import Account
from app.database.models.collection.reward import Redemption, RewardOffer
from app.database.repositories.base import BaseRepository


class RewardOfferRepository(BaseRepository[RewardOffer]):
    """Access to reward offers."""

    model = RewardOffer
    label = "Offre"

    async def list_ordered(self, *, active_only: bool) -> Sequence[RewardOffer]:
        """Offers in display order (active ones only for contributors)."""
        stmt = select(RewardOffer).order_by(RewardOffer.sort_order, RewardOffer.cost_points, RewardOffer.title)
        if active_only:
            stmt = stmt.where(RewardOffer.is_active.is_(True))
        return (await self.session.execute(stmt)).scalars().all()

    async def get_for_update(self, offer_id: str) -> RewardOffer | None:
        """Offer locked until the end of the transaction (its stock is about to change)."""
        stmt = select(RewardOffer).where(RewardOffer.id == offer_id).with_for_update()
        return (await self.session.execute(stmt)).scalar_one_or_none()

    async def max_sort_order(self) -> int:
        """Highest display order, to put a new offer after the others."""
        return int((await self.session.execute(select(func.coalesce(func.max(RewardOffer.sort_order), 0)))).scalar())


class RedemptionRepository(BaseRepository[Redemption]):
    """Access to point exchange requests."""

    model = Redemption
    label = "Demande d'échange"

    def admin_query(self, status: RedemptionStatus | None) -> Select:
        """Requests, the oldest pending first (served first come, first served), the latest decided first."""
        stmt = select(Redemption)
        if status is not None:
            stmt = stmt.where(Redemption.status == status)
        if status == RedemptionStatus.PENDING:
            return stmt.order_by(Redemption.created_at, Redemption.id)
        return stmt.order_by(Redemption.created_at.desc(), Redemption.id)

    async def latest_for_account(self, account_id: str, limit: int) -> Sequence[Redemption]:
        """Requests of the whole account (all its phones), newest first."""
        stmt = (
            select(Redemption)
            .where(Redemption.account_id == account_id)
            .order_by(Redemption.created_at.desc(), Redemption.id)
            .limit(limit)
        )
        return (await self.session.execute(stmt)).unique().scalars().all()

    async def get_for_update(self, redemption_id: str) -> Redemption | None:
        """Request locked until the end of the transaction (its status is about to change)."""
        stmt = select(Redemption).where(Redemption.id == redemption_id).with_for_update(of=Redemption)
        return (await self.session.execute(stmt)).unique().scalar_one_or_none()

    async def count_for_offer(self, offer_id: str) -> int:
        """Number of requests made on an offer."""
        stmt = select(func.count()).where(Redemption.offer_id == offer_id)
        return int((await self.session.execute(stmt)).scalar_one())

    async def lock_account(self, account_id: str) -> None:
        """Lock the account row: two exchanges of the same account are then made one after the other."""
        await self.session.execute(select(Account.id).where(Account.id == account_id).with_for_update())
