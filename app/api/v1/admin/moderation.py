"""Ce fichier sert à modérer la collecte : voix signalées, comptes suspects et validateurs qui se valident entre eux."""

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
    """Voix signalées : celles signalées à la main d'abord, puis les plus récentes.

    Une voix est signalée quand ses avis sont partagés (voix encore en attente avec au moins un « oui » et un
    « non ») ou quand un administrateur l'a signalée. `status=traite` liste celles déjà gardées ou retirées.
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
    """Signale une voix à la main, avec un motif. Tracé au journal."""
    return await ModerationService(session).flag(recording_id, payload.reason, user)


@router.post(
    "/recordings/{recording_id}/resolution",
    response_model=FlaggedRecordingOut,
    responses=error_responses(404, 409),
)
async def resolve_flagged_recording(
    recording_id: str, payload: FlagResolutionIn, user: Moderator, session: DbSession
) -> dict:
    """Garde ou retire une voix signalée et ferme ses signalements. Tracé au journal.

    Retirer a le même effet que le retrait par son auteur : l'audio est supprimé et la voix n'est plus jamais exportée.
    """
    return await ModerationService(session).resolve(recording_id, payload, user)


@router.get("/contributors", response_model=list[SuspiciousContributorOut])
async def list_suspicious_contributors(_: Reader, session: DbSession) -> list[dict]:
    """Comptes suspects : volume anormal en un jour, taux de rejet élevé ou voix de durée quasi identique en série."""
    return await ModerationService(session).suspicious_contributors()


@router.get("/validator-pairs", response_model=list[ValidatorPairOut])
async def list_validator_pairs(_: Reader, session: DbSession) -> list[dict]:
    """Validateurs croisés : paires qui donnent surtout leurs « oui » aux voix l'une de l'autre."""
    return await ModerationService(session).validator_pairs()
