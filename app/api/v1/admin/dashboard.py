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
from app.services.collection.dashboard_service import DashboardService


router = APIRouter(tags=["Administration : Tableau de bord"], responses=error_responses(401, 403))


@router.get("/dashboard", response_model=DashboardOut)
async def get_dashboard(
    _: Annotated[AuthenticatedUser, Depends(require(Permission.DASHBOARD_READ))], session: DbSession
) -> dict:
    """Heures collectées et validées par langue, et équilibre des voix (genre, âge, région).

    `breakdowns` donne aussi, par région, genre, tranche d'âge et parcours (simple ou challenger), le nombre de voix
    et les heures collectées et validées. Les voix retirées sont exclues.
    """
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
    filename = f"kumakaan-{language_code or 'toutes'}-{status}.csv"
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/exports/dataset.zip", response_class=FileResponse, responses={200: {"content": {"application/zip": {}}}})
async def export_dataset_archive(
    user: Annotated[AuthenticatedUser, Depends(require(Permission.DATASET_EXPORT))],
    session: DbSession,
    language_code: str | None = Query(None, alias="languageCode"),
    status: RecordingStatus = Query(RecordingStatus.VALIDATED),
) -> FileResponse:
    """Jeu de données en ZIP : `audio/` (fichiers des voix), `metadata.csv` et `README.md`.

    `metadata.csv` est un CSV standard (« , », UTF-8) : le manifeste du CSV précédé de la colonne `file_name`
    (chemin du fichier dans l'archive, format « audiofolder » de Hugging Face). Un fichier audio absent du disque est
    ignoré et compté dans `README.md`. Les voix retirées ne sont jamais exportées. Chaque export est tracé au journal.
    """
    path = await DashboardService(session).export_archive(language_code, status, user)
    return FileResponse(
        path,
        media_type="application/zip",
        filename=f"kumakaan-{language_code or 'toutes'}-{status}.zip",
        background=BackgroundTask(path.unlink, missing_ok=True),
    )
