"""A collaborator's own campaigns, and the validated voice samples they can listen to."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, status
from fastapi.responses import FileResponse

from app.api.dependencies import DbSession, Pagination, require
from app.core.authentication import AuthenticatedUser
from app.core.exceptions import error_responses
from app.core.permissions import Permission
from app.schemas.collection.campaign import CampaignCreate, CampaignOut, CampaignUpdate, SampleOut
from app.schemas.collection.prompt import ThemeCode
from app.schemas.common.base import Page
from app.services.collection.campaign_service import CampaignService


router = APIRouter(tags=["Collaborateur : Campagnes"], responses=error_responses(401, 403))
Owner = Annotated[AuthenticatedUser, Depends(require(Permission.CAMPAIGNS_OWN))]
Listener = Annotated[AuthenticatedUser, Depends(require(Permission.SAMPLES_LISTEN))]


@router.get("/campaigns", response_model=Page[CampaignOut])
async def list_own_campaigns(user: Owner, session: DbSession, page: Pagination) -> dict:
    """The campaigns created by the signed-in collaborator, the latest first, with their progress."""
    return await CampaignService(session).own_page(user, offset=page.offset, limit=page.limit)


@router.post(
    "/campaigns", response_model=CampaignOut, status_code=status.HTTP_201_CREATED, responses=error_responses(422)
)
async def create_campaign(payload: CampaignCreate, user: Owner, session: DbSession) -> dict:
    """Create a draft campaign; `submit: true` sends it at once to the administrators. Recorded in the audit log."""
    service = CampaignService(session)
    return await service.with_progress(await service.create(payload, user))


@router.get("/campaigns/{campaign_id}", response_model=CampaignOut, responses=error_responses(404))
async def get_own_campaign(campaign_id: str, user: Owner, session: DbSession) -> dict:
    """One campaign of the collaborator; 404 for a campaign of someone else."""
    service = CampaignService(session)
    return await service.with_progress(await service.own(campaign_id, user))


@router.patch("/campaigns/{campaign_id}", response_model=CampaignOut, responses=error_responses(404, 409, 422))
async def update_campaign(campaign_id: str, payload: CampaignUpdate, user: Owner, session: DbSession) -> dict:
    """Change a draft campaign; 409 once it was sent. Recorded in the audit log."""
    service = CampaignService(session)
    return await service.with_progress(await service.update(campaign_id, payload, user))


@router.post("/campaigns/{campaign_id}/submit", response_model=CampaignOut, responses=error_responses(404, 409))
async def submit_campaign(campaign_id: str, user: Owner, session: DbSession) -> dict:
    """Send a draft campaign to the administrators (status `soumise`). Recorded in the audit log."""
    service = CampaignService(session)
    return await service.with_progress(await service.submit(campaign_id, user))


@router.get("/samples", response_model=list[SampleOut], responses=error_responses(422))
async def list_samples(
    _: Listener,
    session: DbSession,
    language_code: str = Query(alias="languageCode", min_length=2, max_length=8),
    theme: ThemeCode | None = None,
) -> list:
    """A few validated voices of a language (and theme), picked at random, without anything about who speaks."""
    return await CampaignService(session).samples(language_code, theme)


@router.get(
    "/samples/{recording_id}/audio",
    response_class=FileResponse,
    responses={200: {"content": {"audio/*": {}}}} | error_responses(404),
)
async def get_sample_audio(recording_id: str, _: Listener, session: DbSession) -> FileResponse:
    """Audio of a validated voice; 404 for any voice not validated."""
    path, mime = await CampaignService(session).sample_audio(recording_id)
    return FileResponse(path, media_type=mime)
