"""Ce fichier sert à exposer les sondes de santé (vivacité et disponibilité)."""

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app import __version__
from app.core.config import settings
from app.observability.health_checks import readiness


router = APIRouter(prefix="/health", tags=["Santé"])


@router.get("/live", summary="Sonde de vivacité")
async def live() -> dict:
    """Sonde de vivacité : le processus répond.

    \f

    Returns:
        Le statut, la version et l'environnement.
    """
    return {"status": "ok", "version": __version__, "environment": settings.ENVIRONMENT}


@router.get("/ready", summary="Sonde de disponibilité")
async def ready(request: Request) -> JSONResponse:
    """Sonde de disponibilité : PostgreSQL joignable, Redis joignable s'il est configuré.

    \f

    Args:
        request: requête en cours (accès aux ressources de l'application).

    Returns:
        Le rapport de santé (HTTP 200 si prête, 503 sinon).
    """
    report = await readiness(getattr(request.app.state, "redis", None))
    return JSONResponse(status_code=200 if report["ready"] else 503, content=report)
