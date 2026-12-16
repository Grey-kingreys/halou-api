"""Manage reward offers and the point exchange requests of contributors."""

from typing import Annotated

from fastapi import APIRouter, Depends, status
from fastapi.responses import Response

from app.api.dependencies import DbSession, Pagination, require
from app.core.authentication import AuthenticatedUser
from app.core.constants import RedemptionStatus
from app.core.exceptions import error_responses
from app.core.permissions import Permission
from app.schemas.collection.reward import (
    RedemptionAdminOut,
    RedemptionDecisionIn,
    RewardOfferAdminOut,
    RewardOfferCreate,
    RewardOfferUpdate,
)
from app.schemas.common.base import Page
from app.services.collection.reward_service import RewardService


router = APIRouter(prefix="/rewards", tags=["Administration : Récompenses"], responses=error_responses(401, 403))
Manager = Annotated[AuthenticatedUser, Depends(require(Permission.REWARDS_MANAGE))]


@router.get("/offers", response_model=list[RewardOfferAdminOut])
async def list_offers(_: Manager, session: DbSession) -> list:
    """Every offer, active or not, in display order."""
    return list(await RewardService(session).all_offers())


@router.post(
    "/offers", response_model=RewardOfferAdminOut, status_code=status.HTTP_201_CREATED, responses=error_responses(422)
)
async def create_offer(payload: RewardOfferCreate, user: Manager, session: DbSession) -> object:
    """Add an offer, inactive by default (`isActive: true` shows it at once). Recorded in the audit log."""
    return await RewardService(session).create_offer(payload, user)


@router.patch("/offers/{offer_id}", response_model=RewardOfferAdminOut, responses=error_responses(404, 422))
async def update_offer(offer_id: str, payload: RewardOfferUpdate, user: Manager, session: DbSession) -> object:
    """Change an offer; `isActive: false` hides it without touching past requests. Recorded in the audit log."""
    return await RewardService(session).update_offer(offer_id, payload, user)


@router.delete("/offers/{offer_id}", status_code=status.HTTP_204_NO_CONTENT, responses=error_responses(404, 409))
async def delete_offer(offer_id: str, user: Manager, session: DbSession) -> Response:
    """Delete an offer never requested; 409 once it has requests (turn it off instead). Recorded in the audit log."""
    await RewardService(session).delete_offer(offer_id, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/redemptions", response_model=Page[RedemptionAdminOut])
async def list_redemptions(
    _: Manager, session: DbSession, page: Pagination, status: RedemptionStatus | None = None
) -> dict:
    """Exchange requests: the oldest pending first; served or refused ones, the latest first."""
    return await RewardService(session).redemptions_page(status=status, offset=page.offset, limit=page.limit)


@router.post(
    "/redemptions/{redemption_id}/decision", response_model=RedemptionAdminOut, responses=error_responses(404, 409)
)
async def decide_redemption(
    redemption_id: str, payload: RedemptionDecisionIn, user: Manager, session: DbSession
) -> object:
    """Mark a pending request as served, or refuse it: refusing gives the points back. Recorded in the audit log.

    In the demo nothing is actually sent to the contributor.
    """
    return await RewardService(session).decide(redemption_id, payload, user)
