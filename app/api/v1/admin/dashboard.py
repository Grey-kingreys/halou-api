"""Ce fichier sert à exposer le tableau de bord de la collecte et l'export du jeu de données."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import FileResponse, Response
from starlette.background import BackgroundTask

from app.api.dependencies import DbSession, Pagination, require
from app.core.authentication import AuthenticatedUser
from app.core.constants import RecordingStatus
from app.core.exceptions import error_responses
from app.core.permissions import Permission
from app.schemas.collection.dashboard import DashboardOut, DatasetRowOut
from app.schemas.common.base import Page
from app.services.collection.dashboard_service import DashboardService, DatasetFilters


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


def dataset_filters(
    language_code: str | None = Query(None, alias="languageCode", description="Code de la langue (toutes si absent)."),
    status: RecordingStatus = Query(RecordingStatus.VALIDATED, description="Statut des voix (valide par défaut)."),
    date_from: date | None = Query(None, alias="dateFrom", description="Premier jour enregistré (AAAA-MM-JJ)."),
    date_to: date | None = Query(None, alias="dateTo", description="Dernier jour enregistré, inclus (AAAA-MM-JJ)."),
    q: str | None = Query(
        None, max_length=100, description="Texte cherché dans l'identifiant, la transcription et la consigne."
    ),
) -> DatasetFilters:
    """Filtres communs à la liste « Données » et aux exports : l'export contient exactement ce que le tableau montre."""
    return DatasetFilters(language_code=language_code, status=status, date_from=date_from, date_to=date_to, search=q)


Filters = Annotated[DatasetFilters, Depends(dataset_filters)]
Exporter = Annotated[AuthenticatedUser, Depends(require(Permission.DATASET_EXPORT))]


@router.get("/dataset", response_model=Page[DatasetRowOut])
async def list_dataset(_: Exporter, session: DbSession, page: Pagination, filters: Filters) -> dict:
    """Voix du jeu de données, les plus récentes d'abord : les colonnes du CSV d'export, en JSON.

    Mêmes filtres et même droit que les exports CSV et ZIP, qui contiennent exactement ces lignes. Les voix retirées
    n'apparaissent jamais. `audioUrl` est l'adresse d'écoute (avec le jeton du back-office).
    """
    return await DashboardService(session).list_dataset(filters, offset=page.offset, limit=page.limit)


@router.get("/exports/dataset.csv", response_class=Response, responses={200: {"content": {"text/csv": {}}}})
async def export_dataset(user: Exporter, session: DbSession, filters: Filters) -> Response:
    """Manifeste CSV du jeu de données (« ; », UTF-8) : une ligne par voix, chemin du fichier et profil du locuteur.

    Filtres : langue, statut, jours d'enregistrement et recherche (les mêmes que `GET /admin/dataset`). Les voix retirées
    ne sont jamais exportées. Chaque export est tracé au journal (Avertissement).
    """
    content = await DashboardService(session).export_manifest(filters, user)
    filename = f"kumakaan-{filters.language_code or 'toutes'}-{filters.status}.csv"
    return Response(
        content,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/exports/dataset.zip", response_class=FileResponse, responses={200: {"content": {"application/zip": {}}}})
async def export_dataset_archive(user: Exporter, session: DbSession, filters: Filters) -> FileResponse:
    """Jeu de données en ZIP : `audio/` (fichiers des voix), `metadata.csv` et `README.md`.

    `metadata.csv` est un CSV standard (« , », UTF-8) : le manifeste du CSV précédé de la colonne `file_name`
    (chemin du fichier dans l'archive, format « audiofolder » de Hugging Face). Un fichier audio absent du disque est
    ignoré et compté dans `README.md`. Les voix retirées ne sont jamais exportées. Chaque export est tracé au journal.
    """
    path = await DashboardService(session).export_archive(filters, user)
    return FileResponse(
        path,
        media_type="application/zip",
        filename=f"kumakaan-{filters.language_code or 'toutes'}-{filters.status}.zip",
        background=BackgroundTask(path.unlink, missing_ok=True),
    )
