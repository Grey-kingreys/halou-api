"""Ce fichier sert à rechercher les entrées du journal d'audit."""

from collections.abc import Sequence
from datetime import datetime

from sqlalchemy import select

from app.database.models.common.audit_log import AuditLog
from app.database.repositories.base import BaseRepository


class AuditRepository(BaseRepository[AuditLog]):
    """Accès au journal d'audit."""

    model = AuditLog
    label = "Entrée du journal"

    async def search(
        self,
        *,
        actor: str | None = None,
        module: str | None = None,
        level: str | None = None,
        since: datetime | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[Sequence[AuditLog], int]:
        """Recherche filtrée dans le journal, des entrées les plus récentes aux plus anciennes.

        Args:
            actor: partie du nom de l'acteur.
            module: module concerné (ex. « Consignes »).
            level: niveau (Info, Avertissement, Critique).
            since: date de début.
            offset: nombre d'entrées à sauter.
            limit: nombre maximal d'entrées.

        Returns:
            (entrées de la page, total).
        """
        stmt = select(AuditLog)
        if actor:
            stmt = stmt.where(AuditLog.actor.ilike(f"%{actor}%"))
        if module:
            stmt = stmt.where(AuditLog.module == module)
        if level:
            stmt = stmt.where(AuditLog.level == level)
        if since:
            stmt = stmt.where(AuditLog.at >= since)
        return await self.paginate(stmt.order_by(AuditLog.at.desc()), offset=offset, limit=limit)
