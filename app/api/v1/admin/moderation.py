"""Moderate the collection: flagged voices, suspicious accounts and validators who validate each other."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import DbSession, Pagination, require
from app.core.authentication import AuthenticatedUser
from app.core.constants import FlagReason, FlagStatus
from app.core.exceptions import error_responses
from app.core.permissions import Permission
from app.schemas.collection.moderation import (
    FlaggedRecordingOut,
    FlagResolutionIn,
    RecordingFlagIn,
    RecordingFlagOut,
    SuspiciousContributorOut,
    ValidatorPairOut,
)
from app.schemas.common.base import Page
from app.services.collection.moderation_service import ModerationService


router = APIRouter(prefix="/moderation", tags=["Administration : Modération"], responses=error_responses(401, 403))
Reader = Annotated[AuthenticatedUser, Depends(require(Permission.MODERATION_READ))]
Moderator = Annotated[AuthenticatedUser, Depends(require(Permission.MODERATION_WRITE))]


@router.get("/recordings", response_model=Page[FlaggedRecordingOut])
async def list_flagged_recordings(
    _: Reader,
    session: DbSession,
    page: Pagination,
    status: FlagStatus = FlagStatus.OPEN,
    reason: FlagReason | None = None,
    language_code: str | None = Query(None, alias="languageCode"),
) -> dict:
    """Flagged voices: those flagged by hand first, then the most recent ones.

    A voice is flagged when its votes are split (a voice still pending with at least one "yes" and one "no") or
    when an administrator flagged it. `status=traite` lists those already kept or removed.
    """
    return await ModerationService(session).flagged_page(
        status=status, reason=reason, language_code=language_code, offset=page.offset, limit=page.limit
    )


@router.post(
    "/recordings/{recording_id}/flags",
    response_model=RecordingFlagOut,
    status_code=201,
    responses=error_responses(404, 409),
)
async def flag_recording(recording_id: str, payload: RecordingFlagIn, user: Moderator, session: DbSession) -> object:
    """Flag a voice by hand, with a reason. Recorded in the audit log."""
    return await ModerationService(session).flag(recording_id, payload.reason, user)


@router.post(
    "/recordings/{recording_id}/resolution",
    response_model=FlaggedRecordingOut,
    responses=error_responses(404, 409),
)
async def resolve_flagged_recording(
    recording_id: str, payload: FlagResolutionIn, user: Moderator, session: DbSession
) -> dict:
    """Keep or remove a flagged voice and close its flags. Recorded in the audit log.

    Removing has the same effect as a withdrawal by its author: the audio is deleted and the voice is never exported.
    """
    return await ModerationService(session).resolve(recording_id, payload, user)


@router.get("/contributors", response_model=list[SuspiciousContributorOut])
async def list_suspicious_contributors(_: Reader, session: DbSession) -> list[dict]:
    """Suspicious accounts: abnormal volume in one day, high rejection rate or a run of nearly identical lengths."""
    return await ModerationService(session).suspicious_contributors()


@router.get("/validator-pairs", response_model=list[ValidatorPairOut])
async def list_validator_pairs(_: Reader, session: DbSession) -> list[dict]:
    """Cross validators: pairs who mostly give their "yes" votes to each other's voices."""
    return await ModerationService(session).validator_pairs()
