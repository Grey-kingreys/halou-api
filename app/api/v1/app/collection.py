"""Ce fichier sert à distribuer les consignes, recevoir les voix, organiser les écoutes et la synchronisation."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, File, Form, Query, UploadFile, status
from fastapi.responses import FileResponse, JSONResponse

from app.api.dependencies import CurrentChallengerContributor, CurrentContributor, DbSession
from app.core.constants import SyncResult
from app.core.exceptions import error_responses
from app.core.storage import audio_response
from app.schemas.collection.prompt import TaskOut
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


@router.get("/tasks", response_model=list[TaskOut])
async def list_tasks(
    contributor: CurrentContributor,
    session: DbSession,
    language_code: str | None = Query(None, alias="languageCode", description="Par défaut, la langue du profil."),
    limit: int = Query(20, ge=1, le=50),
) -> list:
    """Prochaines consignes à enregistrer (à garder sur le téléphone pour travailler hors connexion).

    Jamais une consigne déjà enregistrée par cette personne ; les moins fournies d'abord.
    """
    return list(await PromptService(session).tasks_for(contributor, language_code, limit))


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
    prompt_id: Annotated[
        str,
        Form(alias="promptId", description="Consigne sur laquelle la voix est faite (obligatoire, donne la langue)."),
    ],
    checksum_sha256: Annotated[
        str | None,
        Form(alias="checksumSha256", description="Empreinte calculée par le téléphone (contrôle d'intégrité)."),
    ] = None,
) -> JSONResponse:
    """Envoie une voix (multipart). Renvoyer le même `id` est sans risque : 200 « deja_recu », pas de doublon."""
    recording, result = await RecordingService(session).receive(
        contributor,
        recording_id=id,
        prompt_id=prompt_id,
        duration_ms=duration_ms,
        recorded_at=recorded_at,
        checksum_sha256=checksum_sha256,
        upload=file,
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


@router.get("/validation-tasks", response_model=list[ValidationTaskOut], responses=error_responses(403))
async def list_validation_tasks(
    contributor: CurrentChallengerContributor,
    session: DbSession,
    language_code: str | None = Query(None, alias="languageCode"),
    limit: int = Query(10, ge=1, le=50),
) -> list:
    """Voix d'autres personnes à écouter puis juger d'un geste (oui / non). Réservé aux comptes Challenger."""
    recordings = await RecordingService(session).validation_tasks(contributor, language_code, limit)
    return [
        {
            "id": r.id,
            "language_code": r.language_code,
            "duration_ms": r.duration_ms,
            "audio_url": f"/api/v1/recordings/{r.id}/audio",
            "prompt": r.prompt,
        }
        for r in recordings
    ]


@router.get(
    "/recordings/{recording_id}/audio",
    response_class=FileResponse,
    responses={200: {"content": {"audio/*": {}}}} | error_responses(403, 404),
)
async def get_recording_audio(recording_id: str, contributor: CurrentContributor, session: DbSession) -> FileResponse:
    """Audio d'une voix : pour son auteur, ou pour un compte Challenger qui l'écoute dans la même langue."""
    path, mime = await RecordingService(session).audio_for_listener(contributor, recording_id)
    return audio_response(path, mime)


@router.post("/validations", response_model=SyncBatchResult, responses=error_responses(403))
async def submit_validations(
    payload: ValidationBatch, contributor: CurrentChallengerContributor, session: DbSession
) -> dict:
    """Envoie un ou plusieurs avis (jusqu'à 100, créés hors connexion). Chaque avis a son propre résultat."""
    return {"items": await RecordingService(session).vote_batch(contributor, payload.items)}
