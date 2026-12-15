"""Ce fichier sert à exposer le gestionnaire des rôles et des permissions (super-administrateur).

Écran attendu côté front : une matrice permissions × rôles. Les lignes viennent de `GET /admin/permissions`
(groupées par `group`), les colonnes de `GET /admin/roles`. Enregistrer une colonne = `PATCH /admin/roles/{id}`
avec la liste complète des cases cochées.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, Response

from app.api.dependencies import DbSession, require
from app.core.authentication import AuthenticatedUser
from app.core.exceptions import error_responses
from app.core.permissions import Permission
from app.schemas.common.role import PermissionOut, RoleCreate, RoleDetailOut, RoleUpdate
from app.services.common.role_service import RoleService, permission_catalog


router = APIRouter(tags=["Administration — Rôles et permissions"], responses=error_responses(401, 403))
Admin = Annotated[AuthenticatedUser, Depends(require(Permission.USERS_MANAGE))]


@router.get("/permissions", response_model=list[PermissionOut])
async def list_permissions(admin: Admin) -> list[dict[str, Any]]:
    """Liste le catalogue des permissions (lignes de la matrice).

    \f

    Args:
        admin: super-administrateur authentifié.

    Returns:
        Les permissions, dans l'ordre d'affichage.
    """
    return permission_catalog()


@router.get("/roles", response_model=list[RoleDetailOut])
async def list_roles(admin: Admin, session: DbSession) -> list[dict[str, Any]]:
    """Liste les rôles avec leurs permissions effectives et par défaut (colonnes de la matrice).

    \f

    Args:
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Les trois rôles prévus, puis les rôles personnalisés.
    """
    return await RoleService(session).list_roles()


@router.post("/roles", response_model=RoleDetailOut, status_code=201, responses=error_responses(409, 422))
async def create_role(payload: RoleCreate, admin: Admin, session: DbSession) -> dict[str, Any]:
    """Crée un rôle personnalisé (ex. « Transcripteur », « Relecteur Pular »).

    \f

    Args:
        payload: nom, description et permissions.
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Le rôle créé.
    """
    return await RoleService(session).create(payload, admin)


@router.get("/roles/{role_id}", response_model=RoleDetailOut, responses=error_responses(404))
async def get_role(role_id: int, admin: Admin, session: DbSession) -> dict[str, Any]:
    """Lit un rôle.

    \f

    Args:
        role_id: identifiant du rôle.
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Le rôle.
    """
    return await RoleService(session).get(role_id)


@router.patch("/roles/{role_id}", response_model=RoleDetailOut, responses=error_responses(404, 409, 422))
async def update_role(role_id: int, payload: RoleUpdate, admin: Admin, session: DbSession) -> dict[str, Any]:
    """Modifie un rôle. `permissions` remplace toute la liste ; effet immédiat pour les comptes concernés.

    \f

    Args:
        role_id: identifiant du rôle.
        payload: champs modifiés.
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Le rôle modifié.
    """
    return await RoleService(session).update(role_id, payload, admin)


@router.post("/roles/{role_id}/reset", response_model=RoleDetailOut, responses=error_responses(404, 422))
async def reset_role(role_id: int, admin: Admin, session: DbSession) -> dict[str, Any]:
    """Rétablit les permissions par défaut du Linguiste ou de l'Analyste.

    \f

    Args:
        role_id: identifiant du rôle.
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Le rôle rétabli.
    """
    return await RoleService(session).reset(role_id, admin)


@router.delete("/roles/{role_id}", status_code=204, responses=error_responses(404, 409, 422))
async def delete_role(role_id: int, admin: Admin, session: DbSession) -> Response:
    """Supprime un rôle personnalisé qui n'a plus aucun compte.

    \f

    Args:
        role_id: identifiant du rôle.
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Une réponse vide (204).
    """
    await RoleService(session).delete(role_id, admin)
    return Response(status_code=204)
