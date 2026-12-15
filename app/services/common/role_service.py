"""Ce fichier sert à porter les règles du gestionnaire des rôles et des permissions (super-administrateur).

Règles :
- le Super-administrateur a toutes les permissions, non modifiables : personne ne peut s'enfermer dehors ;
- `users:manage` est réservée au Super-administrateur (sinon : création d'un compte super-admin détournée) ;
- Linguiste et Analyste gardent leur nom ; leurs permissions s'ajustent et se rétablissent par défaut ;
- un rôle personnalisé porte un nom unique (casse ignorée) et ne se supprime que s'il n'a plus de compte ;
- un changement prend effet à la requête suivante des comptes concernés (permissions relues à chaque appel) ;
- chaque changement est tracé au journal en niveau « Avertissement », avec les permissions ajoutées et retirées.
"""

from collections.abc import Sequence
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import AuthenticatedUser
from app.core.constants import AuditAction, LogLevel, RoleName
from app.core.exceptions import ConflictError, ValidationError
from app.core.permissions import (
    PERMISSION_CATALOG,
    RESERVED_PERMISSIONS,
    default_permissions,
    is_system_role,
    overrides_for,
    permissions_for_role,
)
from app.core.sanitization import plain_text
from app.database.models.common.role import Role
from app.database.repositories.common.user_repository import RoleRepository
from app.schemas.common.role import RoleCreate, RoleUpdate
from app.services.common.audit_service import AuditService


MODULE = "Rôles"
MAX_ROLES = 20


def permission_catalog() -> list[dict[str, Any]]:
    """Construit le catalogue des permissions, dans l'ordre d'affichage.

    Returns:
        Une entrée par permission : code, groupe, libellé, description, sensible, réservée.
    """
    return [
        {
            "code": code.value,
            "group": info.group,
            "label": info.label,
            "description": info.description,
            "sensitive": info.sensitive,
            "reserved": code.value in RESERVED_PERMISSIONS,
        }
        for code, info in PERMISSION_CATALOG.items()
    ]


class RoleService:
    """Consultation et modification des rôles du back-office."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service.

        Args:
            session: session de base de données de la requête.
        """
        self.session = session
        self.repo = RoleRepository(session)
        self.audit = AuditService(session)

    # ------------------------------------------------------------------ lecture
    @staticmethod
    def describe(role: Role, users_count: int) -> dict[str, Any]:
        """Met en forme un rôle pour l'API.

        Args:
            role: rôle.
            users_count: nombre de comptes ayant ce rôle.

        Returns:
            Les champs de `RoleDetailOut`.
        """
        return {
            "id": role.id,
            "name": role.name,
            "description": role.description,
            "is_system": is_system_role(role.name),
            "is_locked": role.name == RoleName.SUPER_ADMIN,
            "permissions": sorted(permissions_for_role(role.name, role.permission_overrides)),
            "default_permissions": sorted(
                permissions_for_role(role.name) if role.name == RoleName.SUPER_ADMIN else default_permissions(role.name)
            ),
            "users_count": users_count,
            "updated_at": role.updated_at,
        }

    async def list_roles(self) -> list[dict[str, Any]]:
        """Liste les rôles : les trois rôles prévus d'abord, puis les rôles personnalisés par nom.

        Returns:
            Les rôles mis en forme.
        """
        counts = await self.repo.users_count_by_role()
        order = [str(r) for r in RoleName]
        roles: Sequence[Role] = await self.repo.list(limit=MAX_ROLES + len(order))
        ranked = sorted(
            roles, key=lambda r: (order.index(r.name) if r.name in order else len(order), r.name.casefold())
        )
        return [self.describe(role, counts.get(role.id, 0)) for role in ranked]

    async def get(self, role_id: int) -> dict[str, Any]:
        """Lit un rôle.

        Args:
            role_id: identifiant du rôle.

        Returns:
            Le rôle mis en forme.

        Raises:
            NotFoundError: rôle inconnu.
        """
        role = await self.repo.get_or_404(role_id)
        return self.describe(role, (await self.repo.users_count_by_role()).get(role.id, 0))

    # ------------------------------------------------------------------ écriture
    async def create(self, payload: RoleCreate, admin: AuthenticatedUser) -> dict[str, Any]:
        """Crée un rôle personnalisé.

        Args:
            payload: nom, description et permissions.
            admin: super-administrateur authentifié.

        Returns:
            Le rôle créé, mis en forme.

        Raises:
            ConflictError: nom déjà pris (casse ignorée).
            ValidationError: nom vide une fois nettoyé, permission réservée, trop de rôles.
        """
        name = self._clean_name(payload.name)
        await self._ensure_name_free(name)
        if await self.repo.count() >= MAX_ROLES:
            raise ValidationError(f"Impossible de dépasser {MAX_ROLES} rôles.")
        granted = self._check_grantable(payload.permissions)
        role = await self.repo.create(
            name=name,
            description=plain_text(payload.description) or None,
            permission_overrides=overrides_for(name, granted),
        )
        await self._log(AuditAction.CREATE, role, admin, {"added": sorted(granted), "removed": []})
        return self.describe(role, 0)

    async def update(self, role_id: int, payload: RoleUpdate, admin: AuthenticatedUser) -> dict[str, Any]:
        """Modifie un rôle.

        Args:
            role_id: identifiant du rôle.
            payload: champs modifiés ; `permissions` est la liste complète voulue.
            admin: super-administrateur authentifié.

        Returns:
            Le rôle modifié, mis en forme.

        Raises:
            NotFoundError: rôle inconnu.
            ConflictError: nouveau nom déjà pris.
            ValidationError: renommage d'un rôle prévu, permissions du Super-administrateur, permission réservée.
        """
        role = await self.repo.get_or_404(role_id)
        changes = payload.model_dump(exclude_unset=True)
        fields: dict[str, Any] = {}
        if "name" in changes:
            name = self._clean_name(changes["name"])
            if name != role.name:
                if is_system_role(role.name):
                    raise ValidationError("Les rôles Super-administrateur, Linguiste et Analyste ne se renomment pas.")
                await self._ensure_name_free(name, ignore_id=role.id)
                fields["name"] = name
        if "description" in changes:
            fields["description"] = plain_text(changes["description"] or "") or None
        before = permissions_for_role(role.name, role.permission_overrides)
        after = before
        if "permissions" in changes:
            if role.name == RoleName.SUPER_ADMIN:
                raise ValidationError("Le Super-administrateur a toujours toutes les permissions.")
            after = self._check_grantable(changes["permissions"])
            fields["permission_overrides"] = overrides_for(fields.get("name", role.name), after)
        if fields:
            await self.repo.update(role, **fields)
        diff = {"added": sorted(after - before), "removed": sorted(before - after)}
        await self._log(AuditAction.UPDATE, role, admin, {"fields": sorted(changes), **diff})
        return await self.get(role.id)

    async def reset(self, role_id: int, admin: AuthenticatedUser) -> dict[str, Any]:
        """Rétablit les permissions par défaut d'un rôle prévu (Linguiste, Analyste).

        Args:
            role_id: identifiant du rôle.
            admin: super-administrateur authentifié.

        Returns:
            Le rôle rétabli, mis en forme.

        Raises:
            NotFoundError: rôle inconnu.
            ValidationError: rôle personnalisé (pas de valeurs par défaut).
        """
        role = await self.repo.get_or_404(role_id)
        if not is_system_role(role.name):
            raise ValidationError("Un rôle personnalisé n'a pas de permissions par défaut.")
        before = permissions_for_role(role.name, role.permission_overrides)
        await self.repo.update(role, permission_overrides={})
        after = permissions_for_role(role.name)
        diff = {"added": sorted(after - before), "removed": sorted(before - after)}
        await self._log(AuditAction.UPDATE, role, admin, {"reset": True, **diff})
        return await self.get(role.id)

    async def delete(self, role_id: int, admin: AuthenticatedUser) -> None:
        """Supprime un rôle personnalisé sans compte.

        Args:
            role_id: identifiant du rôle.
            admin: super-administrateur authentifié.

        Raises:
            NotFoundError: rôle inconnu.
            ValidationError: rôle prévu par le cahier des charges.
            ConflictError: des comptes ont encore ce rôle.
        """
        role = await self.repo.get_or_404(role_id)
        if is_system_role(role.name):
            raise ValidationError("Les rôles Super-administrateur, Linguiste et Analyste ne se suppriment pas.")
        users = (await self.repo.users_count_by_role()).get(role.id, 0)
        if users:
            raise ConflictError(
                f"{users} compte(s) ont encore ce rôle : attribuez-leur un autre rôle avant de le supprimer.",
                details={"usersCount": users},
            )
        await self._log(
            AuditAction.DELETE,
            role,
            admin,
            {"removed": sorted(permissions_for_role(role.name, role.permission_overrides))},
        )
        await self.repo.delete(role)

    # ------------------------------------------------------------------ règles
    @staticmethod
    def _clean_name(raw: str) -> str:
        """Nettoie un nom de rôle (texte brut, espaces multiples réduits).

        Args:
            raw: nom reçu.

        Returns:
            Le nom nettoyé.

        Raises:
            ValidationError: nom trop court une fois nettoyé.
        """
        name = " ".join((plain_text(raw) or "").split())
        if len(name) < 2:
            raise ValidationError(
                "Les données fournies sont invalides.", details={"fields": {"name": "Nom trop court."}}
            )
        return name

    async def _ensure_name_free(self, name: str, ignore_id: int | None = None) -> None:
        """Vérifie qu'aucun autre rôle ne porte ce nom (casse ignorée).

        Args:
            name: nom voulu.
            ignore_id: rôle à ignorer (celui qu'on renomme).

        Raises:
            ConflictError: nom déjà pris.
        """
        existing = await self.repo.get_by_name_insensitive(name)
        if existing is not None and existing.id != ignore_id:
            raise ConflictError(f"Un rôle s'appelle déjà « {existing.name} ».")

    @staticmethod
    def _check_grantable(permissions: list[str]) -> set[str]:
        """Refuse les permissions réservées au Super-administrateur.

        Args:
            permissions: permissions voulues (codes déjà validés par le schéma).

        Returns:
            Les permissions, en ensemble.

        Raises:
            ValidationError: permission réservée demandée.
        """
        reserved = sorted(set(permissions) & RESERVED_PERMISSIONS)
        if reserved:
            raise ValidationError(
                "Cette permission est réservée au Super-administrateur.",
                details={"fields": {"permissions": f"Réservée : {', '.join(reserved)}."}},
            )
        return set(permissions)

    async def _log(self, action: str, role: Role, admin: AuthenticatedUser, details: dict[str, Any]) -> None:
        """Trace un changement de rôle au journal, en niveau « Avertissement ».

        Args:
            action: type d'action.
            role: rôle concerné.
            admin: auteur.
            details: champs modifiés, permissions ajoutées et retirées.
        """
        await self.audit.log(
            actor=admin.full_name,
            actor_id=admin.id,
            action=action,
            module=MODULE,
            resource=role.name,
            level=LogLevel.WARNING,
            ip_address=admin.ip,
            details=details,
        )
