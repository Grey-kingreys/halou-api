"""Ce fichier sert à exposer le tableau de bord de la collecte et l'export du jeu de données."""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse, Response
from starlette.background import BackgroundTask

from app.api.dependencies import DbSession, require
from app.core.authentication import AuthenticatedUser
from app.core.constants import RecordingStatus
from app.core.exceptions import error_responses
from app.core.permissions import Permission
from app.schemas.collection.dashboard import DashboardOut
from app.services.collection.dashboard_service import DashboardService, export_huggingface


router = APIRouter(tags=["Administration : Tableau de bord"], responses=error_responses(401, 403))


@router.get("/dashboard", response_model=DashboardOut)
async def get_dashboard(
    _: Annotated[AuthenticatedUser, Depends(require(Permission.DASHBOARD_READ))], session: DbSession
) -> dict:
    """Heures collectées et validées par langue, et équilibre des voix (genre, âge, région)."""
    return await DashboardService(session).dashboard()


@router.get("/exports/dataset.csv", response_class=Response, responses={200: {"content": {"text/csv": {}}}})
async def export_dataset(
    user: Annotated[AuthenticatedUser, Depends(require(Permission.DATASET_EXPORT))],
    session: DbSession,
    language_code: str | None = Query(None, alias="languageCode"),
    status: RecordingStatus = Query(RecordingStatus.VALIDATED),
) -> Response:
    """Manifeste CSV du jeu de données (« ; », UTF-8) : une ligne par voix, chemin du fichier et profil du locuteur.

    Les voix retirées ne sont jamais exportées. Chaque export est tracé au journal (Avertissement).
    """
    content = await DashboardService(session).export_manifest(language_code, status, user)
    filename = f"kuma-{language_code or 'toutes'}-{status}.csv"
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get(
    "/exports/huggingface.zip",
    response_class=FileResponse,
    responses={200: {"content": {"application/zip": {}}}},
)
async def export_huggingface_archive(
    user: Annotated[AuthenticatedUser, Depends(require(Permission.DATASET_EXPORT))],
    session: DbSession,
    language_code: str | None = Query(None, alias="languageCode"),
    status: RecordingStatus = Query(RecordingStatus.VALIDATED),
) -> FileResponse:
    """Archive Hugging Face (WEB-04) : audios validés + `metadata.csv` par partie + fiche `README.md`.

    Format « audiofolder » : `load_dataset("audiofolder", data_dir="data")`. Découpage train / validation /
    test par locuteur (une personne n'est que dans une partie), stable d'un export à l'autre.
    Les voix retirées ne sont jamais exportées ; chaque export est tracé au journal (Avertissement).
    """
    path, _written = await export_huggingface(session, language_code, status, user)
    await session.commit()  # l'entrée du journal est écrite avant l'envoi du fichier
    return FileResponse(
        path,
        media_type="application/zip",
        filename=f"kumakaan-{language_code or 'toutes'}-{status}.zip",
        background=BackgroundTask(path.unlink, missing_ok=True),
    )
