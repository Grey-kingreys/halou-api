"""Reward offers and point exchanges (simulated in the demo: nothing is actually sent).

Rules:
- Only a Challenger account can exchange points: they are its confirmed points, all its phones together.
- The points are debited as soon as the request is made, so they cannot be spent twice. A refused request gives
  them back and puts the offer back in stock; a served request keeps them spent.
- The phone creates the request identifier: sending the same request again returns it without a second debit.
- Two requests of the same account are made one after the other (the account row is locked), so the balance can
  never go below zero.
"""

from collections.abc import Sequence

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import AuthenticatedUser
from app.core.constants import AuditAction, LogLevel, RedemptionStatus, SyncResult
from app.core.exceptions import (
    AccountRequiredError,
    ConflictError,
    InsufficientPointsError,
    NotFoundError,
    OfferUnavailableError,
)
from app.database.base import utcnow
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.reward import Redemption, RewardOffer
from app.database.repositories.collection.reward_repository import RedemptionRepository, RewardOfferRepository
from app.schemas.collection.reward import RedemptionDecisionIn, RewardOfferCreate, RewardOfferUpdate
from app.services.collection.points_service import PointsService
from app.services.common.audit_service import AuditService


MODULE = "Récompenses"


class RewardService:
    """Reward rules."""

    def __init__(self, session: AsyncSession) -> None:
        """Set up the service with the request session."""
        self.session = session
        self.offers = RewardOfferRepository(session)
        self.redemptions = RedemptionRepository(session)
        self.points = PointsService(session)

    # ------------------------------------------------------------------ contributors
    async def active_offers(self) -> Sequence[RewardOffer]:
        """Offers shown to contributors, in display order."""
        return await self.offers.list_ordered(active_only=True)

    async def my_requests(self, contributor: Contributor, limit: int = 50) -> Sequence[Redemption]:
        """The last exchange requests of the contributor's account, newest first.

        Raises:
            AccountRequiredError: phone without a Challenger account.
        """
        if not contributor.account_id:
            raise AccountRequiredError("Créez votre compte pour échanger vos points.")
        return await self.redemptions.latest_for_account(contributor.account_id, limit)

    async def request(self, contributor: Contributor, redemption_id: str, offer_id: str) -> dict:
        """Create an exchange request and debit its points (idempotent on `redemption_id`).

        Returns:
            result (accepte or deja_recu), redemption, confirmed_points.

        Raises:
            AccountRequiredError: phone without a Challenger account.
            ConflictError: identifier already used by another phone or for another offer.
            NotFoundError: unknown offer.
            OfferUnavailableError: offer turned off or out of stock.
            InsufficientPointsError: not enough confirmed points.
        """
        if not contributor.account_id:
            raise AccountRequiredError("Créez votre compte pour échanger vos points.")
        account_id = contributor.account_id
        await self.redemptions.lock_account(account_id)

        existing = await self.redemptions.get(redemption_id)
        if existing is not None:
            if existing.contributor_id != contributor.id or existing.offer_id != offer_id:
                raise ConflictError("Cet identifiant de demande est déjà utilisé.", details={"id": redemption_id})
            return {
                "result": SyncResult.ALREADY_RECEIVED,
                "redemption": existing,
                "confirmed_points": await self.points.account_total(account_id),
            }

        offer = await self.offers.get_for_update(offer_id)
        if offer is None:
            raise NotFoundError("Offre introuvable.", details={"id": offer_id})
        if not offer.is_active:
            raise OfferUnavailableError(details={"reason": "inactive"})
        if not offer.in_stock:
            raise OfferUnavailableError(details={"reason": "stock_epuise"})
        balance = await self.points.account_total(account_id)
        if balance < offer.cost_points:
            raise InsufficientPointsError(details={"confirmedPoints": balance, "costPoints": offer.cost_points})

        try:
            async with self.session.begin_nested():
                redemption = await self.redemptions.create(
                    id=redemption_id,
                    contributor_id=contributor.id,
                    account_id=account_id,
                    offer_id=offer.id,
                    offer_title=offer.title,
                    display_value=offer.display_value,
                    points=offer.cost_points,
                    status=RedemptionStatus.PENDING,
                )
        except IntegrityError:  # same identifier sent at the same time by another account
            raise ConflictError("Cet identifiant de demande est déjà utilisé.", details={"id": redemption_id}) from None
        if offer.stock is not None:
            offer.stock -= 1
        await self.points.debit_for(redemption)
        return {
            "result": SyncResult.ACCEPTED,
            "redemption": redemption,
            "confirmed_points": balance - offer.cost_points,
        }

    # ------------------------------------------------------------------ back office: offers
    async def all_offers(self) -> Sequence[RewardOffer]:
        """Every offer, active or not, in display order."""
        return await self.offers.list_ordered(active_only=False)

    async def create_offer(self, payload: RewardOfferCreate, user: AuthenticatedUser) -> RewardOffer:
        """Add an offer (after the others unless an order is given)."""
        data = payload.model_dump()
        if data["sort_order"] is None:
            data["sort_order"] = await self.offers.max_sort_order() + 1
        offer = await self.offers.create(**data)
        await self._log(user, AuditAction.CREATE, offer.title, {"coutPoints": offer.cost_points})
        return offer

    async def update_offer(self, offer_id: str, payload: RewardOfferUpdate, user: AuthenticatedUser) -> RewardOffer:
        """Change an offer; past requests keep the title, value and points they were made with."""
        offer = await self.offers.get_or_404(offer_id)
        changes = payload.model_dump(exclude_unset=True)
        await self.offers.update(offer, **changes)
        await self._log(user, AuditAction.UPDATE, offer.title, {key: str(value) for key, value in changes.items()})
        return offer

    async def delete_offer(self, offer_id: str, user: AuthenticatedUser) -> None:
        """Delete an offer that was never requested (otherwise turn it off instead).

        Raises:
            ConflictError: the offer already has requests.
        """
        offer = await self.offers.get_or_404(offer_id)
        if await self.redemptions.count_for_offer(offer.id):
            raise ConflictError(
                "Des demandes d'échange portent sur cette offre : désactivez-la plutôt que de la supprimer.",
                details={"id": offer.id},
            )
        await self.offers.delete(offer)
        await self._log(user, AuditAction.DELETE, offer.title)

    # ------------------------------------------------------------------ back office: requests
    async def redemptions_page(self, *, status: RedemptionStatus | None, offset: int, limit: int) -> dict:
        """Page of exchange requests, filtered by status."""
        items, total = await self.redemptions.paginate(self.redemptions.admin_query(status), offset=offset, limit=limit)
        return {"items": items, "total": total, "offset": offset, "limit": limit}

    async def decide(self, redemption_id: str, payload: RedemptionDecisionIn, user: AuthenticatedUser) -> Redemption:
        """Serve a pending request, or refuse it: the points are given back and the offer back in stock.

        Raises:
            NotFoundError: unknown request.
            ConflictError: the request was already served or refused.
        """
        redemption = await self.redemptions.get_for_update(redemption_id)
        if redemption is None:
            raise NotFoundError("Demande d'échange introuvable.", details={"id": redemption_id})
        if redemption.status != RedemptionStatus.PENDING:
            raise ConflictError("Cette demande a déjà été traitée.", details={"status": redemption.status})

        refused = payload.status == RedemptionStatus.REFUSED
        if refused:
            await self.points.refund_for(redemption)
            offer = await self.offers.get_for_update(redemption.offer_id)
            if offer is not None and offer.stock is not None:
                offer.stock += 1
        await self.redemptions.update(
            redemption,
            status=payload.status,
            decision_note=payload.note,
            decided_by_id=user.id,
            decided_by_name=user.full_name,
            decided_at=utcnow(),
        )
        await self._log(
            user,
            AuditAction.STATUS,
            redemption.id,
            {"statut": str(payload.status), "points": redemption.points, "note": payload.note or ""},
            level=LogLevel.WARNING if refused else LogLevel.INFO,
        )
        return redemption

    async def _log(
        self,
        user: AuthenticatedUser,
        action: AuditAction,
        resource: str,
        details: dict | None = None,
        level: LogLevel = LogLevel.INFO,
    ) -> None:
        await AuditService(self.session).log(
            actor=user.full_name,
            actor_id=user.id,
            action=action,
            module=MODULE,
            resource=resource,
            level=level,
            ip_address=user.ip,
            details=details,
        )
