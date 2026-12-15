"""Ce fichier sert à distribuer les consignes, recevoir les voix, organiser les écoutes et la synchronisation."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse

from app.api.dependencies import CurrentContributor, DbSession
from app.core.constants import SyncResult
from app.core.exceptions import error_responses
from app.database.models.collection.recording import Recording
from app.schemas.collection.prompt import MissionBatchIn, MissionBatchOut
from app.schemas.collection.recording import (
    RecordingReceipt,
    SyncBatchResult,
    SyncStatusIn,
    SyncStatusOut,
    ValidationBatch,
    ValidationTaskOut,
)
from app.services.collection.prompt_service import PromptService
from app.services.collection.recording_service import RecordingService


router = APIRouter(tags=["Application : Collecte"], responses=error_responses(401))


@router.post("/missions/batch", response_model=MissionBatchOut)
async def reserve_missions(payload: MissionBatchIn, contributor: CurrentContributor, session: DbSession) -> dict:
    """Réserve un lot de missions (10 par défaut) pendant 48 heures (MOB-01, API-01 à API-04).

    À appeler dès qu'il y a du réseau, puis à garder sur le téléphone avec les images et les audios en cache.
    Redemander le lot renvoie d'abord les missions encore réservées : un téléphone qui a perdu sa réponse
    retrouve le même lot. Jamais deux fois la même mission ; une mission pleine sort du circuit ; les missions,
    genres et régions les moins couverts passent en premier.
    """
    missions = await PromptService(session).reserve_batch(contributor, payload.language_code, payload.size)
    until = min((m["expires_at"] for m in missions), default=None)
    return {"missions": missions, "reserved_until": until}


@router.post(
    "/recordings",
    response_model=RecordingReceipt,
    status_code=status.HTTP_201_CREATED,
    responses={200: {"model": RecordingReceipt, "description": "Déjà reçu (renvoi) : rien n'est dupliqué."}}
    | error_responses(404, 409),
)
async def upload_recording(
    contributor: CurrentContributor,
    session: DbSession,
    file: Annotated[UploadFile, File(description="Audio : WAV, OGG, WebM, MP3, M4A, 3GP, AMR ou FLAC.")],
    id: Annotated[str, Form(description="UUID créé par le téléphone (clé d'idempotence).")],
    duration_ms: Annotated[int, Form(alias="durationMs", ge=0)],
    recorded_at: Annotated[datetime, Form(alias="recordedAt", description="Heure du téléphone (ISO 8601).")],
    prompt_id: Annotated[str | None, Form(alias="promptId")] = None,
    language_code: Annotated[str | None, Form(alias="languageCode")] = None,
    checksum_sha256: Annotated[
        str | None,
        Form(alias="checksumSha256", description="Empreinte calculée par le téléphone (contrôle d'intégrité)."),
    ] = None,
    level_dbfs: Annotated[
        float | None, Form(alias="levelDbfs", ge=-120, le=0, description="Niveau sonore mesuré sur place (MOB-02).")
    ] = None,
    attempts: Annotated[int, Form(ge=1, le=50, description="Essais avant de garder (SIM-07).")] = 1,
) -> JSONResponse:
    """Envoie une voix (multipart). Renvoyer le même `id` est sans risque : 200 « deja_recu », pas de doublon."""
    recording, result = await RecordingService(session).receive(
        contributor,
        recording_id=id,
        language_code=language_code,
        prompt_id=prompt_id,
        duration_ms=duration_ms,
        recorded_at=recorded_at,
        checksum_sha256=checksum_sha256,
        upload=file,
        level_dbfs=level_dbfs,
        attempts=attempts,
    )
    body = RecordingReceipt.model_validate(
        {"id": recording.id, "result": result, "status": recording.status, "received_at": recording.received_at}
    ).model_dump(mode="json", by_alias=True)
    code = status.HTTP_201_CREATED if result == SyncResult.ACCEPTED else status.HTTP_200_OK
    return JSONResponse(status_code=code, content=body)


@router.post("/sync/status", response_model=SyncStatusOut)
async def sync_status(payload: SyncStatusIn, contributor: CurrentContributor, session: DbSession) -> dict:
    """Au retour du réseau : quels éléments de la file locale le serveur a-t-il déjà ? (le téléphone les efface)."""
    return await RecordingService(session).sync_status(contributor, payload.recording_ids, payload.validation_ids)


@router.get("/validation-tasks", response_model=list[ValidationTaskOut])
async def list_validation_tasks(
    contributor: CurrentContributor,
    session: DbSession,
    language_code: str | None = Query(None, alias="languageCode"),
    limit: int = Query(10, ge=1, le=50),
) -> list:
    """Voix d'autres personnes à écouter puis juger d'un geste (oui / non)."""
    recordings = await RecordingService(session).validation_tasks(contributor, language_code, limit)
    return [
        {
            "id": r.id,
            "language_code": r.language_code,
            "duration_ms": r.duration_ms,
            "audio_url": f"/api/v1/recordings/{r.id}/audio",
            "prompt_id": r.prompt_id,
            "image_url": r.prompt.image_url if r.prompt else None,
            "prompt_audio_url": _prompt_audio_url(r),
        }
        for r in recordings
    ]


@router.get(
    "/recordings/{recording_id}/audio",
    response_class=FileResponse,
    responses={200: {"content": {"audio/*": {}}}} | error_responses(403, 404),
)
async def get_recording_audio(recording_id: str, contributor: CurrentContributor, session: DbSession) -> FileResponse:
    """Audio d'une voix : pour son auteur, ou pour une écoute de validation dans la même langue."""
    path, mime = await RecordingService(session).audio_for_listener(contributor, recording_id)
    return FileResponse(path, media_type=mime)


@router.post("/validations", response_model=SyncBatchResult)
async def submit_validations(payload: ValidationBatch, contributor: CurrentContributor, session: DbSession) -> dict:
    """Envoie un ou plusieurs avis (jusqu'à 100, créés hors connexion). Chaque avis a son propre résultat."""
    return {"items": await RecordingService(session).vote_batch(contributor, payload.items)}


def _prompt_audio_url(recording: Recording) -> str | None:
    audio = recording.prompt.audio_for(recording.language_code) if recording.prompt else None
    return audio.audio_url if audio else None
