"""Ce fichier sert à écrire les entrées du journal d'audit."""

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import ID_PREFIXES, LogLevel
from app.database.base import new_reference
from app.database.models.common.audit_log import AuditLog
from app.observability.correlation import get_correlation_id


class AuditService:
    """Écriture du journal d'activité du back-office.

    À appeler pour chaque action d'un utilisateur du back-office qui change des données, et pour chaque
    export de données personnelles (cahier des charges §33).
    """

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service.

        Args:
            session: session de base de données utilisée par le service.
        """
        self.session = session

    async def log(
        self,
        *,
        actor: str,
        action: str,
        module: str,
        resource: str | None = None,
        result: str = "Succès",
        level: str = LogLevel.INFO,
        actor_id: str | None = None,
        ip_address: str | None = None,
        details: dict[str, Any] | None = None,
    ) -> AuditLog:
        """Ajoute une entrée au journal, avec l'identifiant de corrélation courant.

        Args:
            actor: auteur de l'action (nom affiché).
            action: type d'action (voir `AuditAction`).
            module: module concerné.
            resource: ressource concernée (titre, e-mail…).
            result: résultat (Succès, Échec).
            level: niveau (Info, Avertissement, Critique).
            actor_id: identifiant de l'auteur.
            ip_address: adresse IP de l'auteur.
            details: informations complémentaires.

        Returns:
            L'entrée créée.
        """
        entry = AuditLog(
            id=new_reference(ID_PREFIXES["audit"]),
            actor=actor,
            actor_id=actor_id,
            action=action,
            module=module,
            resource=resource,
            result=result,
            level=level,
            ip_address=ip_address,
            correlation_id=get_correlation_id(),
            details=details or {},
        )
        self.session.add(entry)
        await self.session.flush()
        return entry
