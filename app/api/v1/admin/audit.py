"""Ce fichier sert à consulter le journal d'audit (super-administrateur)."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends, Query

from app.api.dependencies import DbSession, Pagination, require
from app.core.authentication import AuthenticatedUser
from app.core.exceptions import error_responses
from app.core.permissions import Permission
from app.database.repositories.common.audit_repository import AuditRepository
from app.schemas.common.base import Page
from app.schemas.common.user import AuditLogOut


router = APIRouter(prefix="/audit-logs", tags=["Administration : Journal"], responses=error_responses(401, 403))


@router.get("", response_model=Page[AuditLogOut])
async def list_audit_logs(
    admin: Annotated[AuthenticatedUser, Depends(require(Permission.AUDIT_READ))],
    session: DbSession,
    page: Pagination,
    actor: str | None = Query(None, description="Partie du nom de l'auteur"),
    module: str | None = Query(None, description="Module exact, ex. « Consignes »"),
    level: str | None = Query(None, description="Info, Avertissement ou Critique"),
    since: datetime | None = Query(None, description="Date de début (ISO 8601)"),
) -> dict:
    """Recherche dans le journal d'audit, des entrées les plus récentes aux plus anciennes.

    \f

    Args:
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.
        page: pagination.
        actor: filtre sur l'auteur.
        module: filtre sur le module.
        level: filtre sur le niveau.
        since: date de début.

    Returns:
        La page d'entrées du journal.
    """
    items, total = await AuditRepository(session).search(
        actor=actor, module=module, level=level, since=since, offset=page.offset, limit=page.limit
    )
    return {"items": items, "total": total, "offset": page.offset, "limit": page.limit}
