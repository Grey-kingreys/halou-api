"""See every collaborator campaign, activate a submitted one or finish it."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import DbSession, Pagination, require
from app.core.authentication import AuthenticatedUser
from app.core.constants import CampaignStatus
from app.core.exceptions import error_responses
from app.core.permissions import Permission
from app.schemas.collection.campaign import CampaignOut, CampaignStatusIn
from app.schemas.common.base import Page
from app.services.collection.campaign_service import CampaignService


router = APIRouter(prefix="/campaigns", tags=["Administration : Campagnes"], responses=error_responses(401, 403))
Manager = Annotated[AuthenticatedUser, Depends(require(Permission.CAMPAIGNS_MANAGE))]


@router.get("", response_model=Page[CampaignOut])
async def list_campaigns(
    _: Manager, session: DbSession, page: Pagination, status: CampaignStatus | None = None
) -> dict:
    """Every campaign with its progress: the oldest submitted first, otherwise the latest first."""
    return await CampaignService(session).admin_page(status=status, offset=page.offset, limit=page.limit)


@router.post("/{campaign_id}/status", response_model=CampaignOut, responses=error_responses(404, 409, 422))
async def change_campaign_status(
    campaign_id: str, payload: CampaignStatusIn, user: Manager, session: DbSession
) -> dict:
    """Activate a submitted campaign (`active`), or finish a submitted or active one (`terminee`).

    409 when the change is not allowed from the current status. Recorded in the audit log.
    """
    service = CampaignService(session)
    campaign = await service.change_status(campaign_id, payload.status, user)
    return await service.with_progress(campaign)
