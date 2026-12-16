"""Ce fichier sert à exposer la gestion des comptes du back-office et des rôles (super-administrateur)."""

from typing import Annotated

from fastapi import APIRouter, Depends

from app.api.dependencies import DbSession, Pagination, require
from app.core.authentication import AuthenticatedUser
from app.core.constants import AuditAction, LogLevel, RoleName
from app.core.exceptions import ConflictError, ValidationError, error_responses
from app.core.permissions import Permission
from app.database.models.common.user import User
from app.database.repositories.common.user_repository import RoleRepository, UserRepository
from app.schemas.common.base import Page
from app.schemas.common.user import RoleOut, UserCreate, UserInvitedOut, UserOut, UserUpdate
from app.services.common.audit_service import AuditService
from app.services.common.invitation_service import InvitationService


router = APIRouter(prefix="/users", tags=["Administration : Comptes"], responses=error_responses(401, 403))
Admin = Annotated[AuthenticatedUser, Depends(require(Permission.USERS_MANAGE))]


@router.get("", response_model=Page[UserOut])
async def list_users(admin: Admin, session: DbSession, page: Pagination) -> dict:
    """Liste les comptes du back-office.

    \f

    Args:
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.
        page: pagination (offset, limit).

    Returns:
        La page de comptes.
    """
    repo = UserRepository(session)
    items = await repo.list(offset=page.offset, limit=page.limit, order_by=User.full_name)
    return {"items": items, "total": await repo.count(), "offset": page.offset, "limit": page.limit}


@router.post("", response_model=UserInvitedOut, status_code=201, responses=error_responses(409))
async def create_user(payload: UserCreate, admin: Admin, session: DbSession) -> dict:
    """Crée un compte du back-office sans mot de passe et envoie à la personne un lien pour le choisir (72 h).

    \f

    Args:
        payload: identité et rôle.
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Le compte créé et `invitation_email_sent` (faux si l'email n'a pas pu partir : renvoyer l'invitation).

    Raises:
        ConflictError: e-mail déjà utilisé.
        ValidationError: rôle inconnu.
    """
    users, roles = UserRepository(session), RoleRepository(session)
    if await users.get_by_email(payload.email):
        raise ConflictError("Un compte utilise déjà cet e-mail.")
    role = await roles.get_by_name(payload.role)
    if role is None:
        raise ValidationError(f"Rôle inconnu : {payload.role}")
    user = await users.create(
        email=payload.email.lower(),
        full_name=payload.full_name,
        role_id=role.id,
    )
    await session.refresh(user, attribute_names=["role"])
    sent = await InvitationService(session).invite(user, actor=admin.full_name, actor_id=admin.id, ip=admin.ip)
    return {**UserOut.model_validate(user).model_dump(), "invitation_email_sent": sent}


@router.post(
    "/{user_id}/invitation",
    response_model=UserInvitedOut,
    responses=error_responses(404, 409),
    summary="Renvoyer l'invitation",
)
async def resend_invitation(user_id: str, admin: Admin, session: DbSession) -> dict:
    """Renvoie l'email d'invitation (nouveau lien, les précédents deviennent invalides).

    \f

    Args:
        user_id: identifiant du compte.
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Le compte et `invitation_email_sent`.

    Raises:
        ConflictError: la personne a déjà choisi son mot de passe.
    """
    user = await UserRepository(session).get_or_404(user_id)
    sent = await InvitationService(session).resend(user, actor=admin.full_name, actor_id=admin.id, ip=admin.ip)
    return {**UserOut.model_validate(user).model_dump(), "invitation_email_sent": sent}


@router.patch("/{user_id}", response_model=UserOut, responses=error_responses(404))
async def update_user(user_id: str, payload: UserUpdate, admin: Admin, session: DbSession) -> User:
    """Modifie un compte (nom, rôle, activation).

    \f

    Args:
        user_id: identifiant du compte.
        payload: champs modifiés.
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Le compte modifié.

    Raises:
        ValidationError: rôle inconnu, désactivation ou changement de rôle de son propre compte, ou retrait du
            dernier super-administrateur actif.
    """
    users = UserRepository(session)
    user = await users.get_or_404(user_id)
    changes = payload.model_dump(exclude_unset=True)  # null explicite déjà refusé par UserUpdate (422)
    if user.id == admin.id and changes.get("is_active") is False:
        raise ValidationError("Vous ne pouvez pas désactiver votre propre compte.")
    if user.id == admin.id and changes.get("role") not in (None, user.role_name):
        raise ValidationError(
            "Vous ne pouvez pas changer votre propre rôle : demandez-le à un autre super-administrateur."
        )
    loses_admin = changes.get("is_active") is False or changes.get("role") not in (None, RoleName.SUPER_ADMIN)
    if (
        user.role_name == RoleName.SUPER_ADMIN
        and user.is_active
        and loses_admin
        and await users.count_active_with_role(RoleName.SUPER_ADMIN) <= 1
    ):
        raise ValidationError("Impossible : la plateforme doit garder au moins un super-administrateur actif.")
    if role_name := changes.pop("role", None):
        role = await RoleRepository(session).get_by_name(role_name)
        if role is None:
            raise ValidationError(f"Rôle inconnu : {role_name}")
        user.role_id = role.id
    await users.update(user, **changes)
    await AuditService(session).log(
        actor=admin.full_name,
        actor_id=admin.id,
        action=AuditAction.UPDATE,
        module="Comptes",
        resource=user.email,
        level=LogLevel.WARNING,
        ip_address=admin.ip,
        details={"fields": sorted([*changes, *(["role"] if role_name else [])])},
    )
    await session.refresh(user, attribute_names=["role"])
    return user


@router.get("/roles", response_model=list[RoleOut], deprecated=True)
async def list_roles(admin: Admin, session: DbSession) -> list:
    """Liste les rôles et leurs ajustements bruts. Remplacée par `GET /admin/roles`, gardée pour le front existant.

    \f

    Args:
        admin: super-administrateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Les rôles.
    """
    return list(await RoleRepository(session).list(limit=20))
