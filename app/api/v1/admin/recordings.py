"""Ce fichier sert à écouter, contrôler et transcrire les voix, et à consulter les contributeurs."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse

from app.api.dependencies import DbSession, Pagination, require
from app.core.authentication import AuthenticatedUser
from app.core.constants import AgeRange, Gender, RecordingStatus, Region
from app.core.exceptions import error_responses
from app.core.permissions import Permission
from app.core.storage import audio_response
from app.database.repositories.collection.contributor_repository import ContributorRepository
from app.database.repositories.collection.recording_repository import RecordingRepository
from app.schemas.collection.contributor import ContributorAdminOut
from app.schemas.collection.recording import RecordingAdminOut, RecordingReview
from app.schemas.common.base import Page
from app.services.collection.recording_service import RecordingService


router = APIRouter(tags=["Administration : Voix"], responses=error_responses(401, 403))
Listener = Annotated[AuthenticatedUser, Depends(require(Permission.RECORDINGS_READ))]
Reviewer = Annotated[AuthenticatedUser, Depends(require(Permission.RECORDINGS_REVIEW))]
ContributorReader = Annotated[AuthenticatedUser, Depends(require(Permission.CONTRIBUTORS_READ))]


@router.get("/recordings", response_model=Page[RecordingAdminOut])
async def list_recordings(
    _: Listener,
    session: DbSession,
    page: Pagination,
    language_code: str | None = Query(None, alias="languageCode"),
    status: RecordingStatus | None = None,
    prompt_id: str | None = Query(None, alias="promptId"),
    contributor_id: str | None = Query(None, alias="contributorId"),
) -> dict:
    """Enregistrements reçus, les plus récents d'abord."""
    repo = RecordingRepository(session)
    stmt = repo.admin_query(
        language_code=language_code, status=status, prompt_id=prompt_id, contributor_id=contributor_id
    )
    items, total = await repo.paginate(stmt, offset=page.offset, limit=page.limit)
    return {"items": items, "total": total, "offset": page.offset, "limit": page.limit}


@router.get("/recordings/{recording_id}", response_model=RecordingAdminOut, responses=error_responses(404))
async def get_recording(recording_id: str, _: Listener, session: DbSession) -> object:
    """Détail d'un enregistrement."""
    return await RecordingRepository(session).get_or_404(recording_id)


@router.get(
    "/recordings/{recording_id}/audio",
    response_class=FileResponse,
    responses={200: {"content": {"audio/*": {}}}} | error_responses(404),
)
async def get_recording_audio(recording_id: str, _: Listener, session: DbSession) -> FileResponse:
    """Écoute d'un enregistrement."""
    path, mime = await RecordingService(session).audio_for_admin(recording_id)
    return audio_response(path, mime)


@router.patch("/recordings/{recording_id}", response_model=RecordingAdminOut, responses=error_responses(404, 409))
async def review_recording(recording_id: str, payload: RecordingReview, user: Reviewer, session: DbSession) -> object:
    """Contrôle d'un linguiste : statut final (prioritaire sur les votes), transcription, note."""
    return await RecordingService(session).review(recording_id, payload, user)


@router.get("/contributors", response_model=Page[ContributorAdminOut])
async def list_contributors(
    _: ContributorReader,
    session: DbSession,
    page: Pagination,
    language_code: str | None = Query(None, alias="languageCode"),
    gender: Gender | None = None,
    age_range: AgeRange | None = Query(None, alias="ageRange"),
    region: Region | None = None,
) -> dict:
    """Contributeurs (pseudonymes) et leur nombre d'enregistrements."""
    repo = ContributorRepository(session)
    stmt = repo.admin_query(language_code=language_code, gender=gender, age_range=age_range, region=region)
    total = await repo.paginate_count(stmt)
    rows = (await session.execute(stmt.offset(page.offset).limit(page.limit))).all()
    items = []
    for contributor, count in rows:
        data = ContributorAdminOut.model_validate(contributor).model_dump()
        data.update(recordings_count=count, has_consent_audio=bool(contributor.consent_audio_path))
        items.append(data)
    return {"items": items, "total": total, "offset": page.offset, "limit": page.limit}
