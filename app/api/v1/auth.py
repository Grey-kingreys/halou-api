"""Ce fichier sert à exposer les routes d'authentification du back-office (connexion, jetons, profil)."""

from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.security import OAuth2PasswordRequestForm

from app.api.dependencies import CurrentUser, DbSession
from app.core.authentication import authenticate, issue_tokens, resolve_user_from_token
from app.core.constants import AuditAction, LogLevel
from app.core.exceptions import AuthenticationError, error_responses
from app.core.rate_limiting import client_ip, rate_limit
from app.core.security import hash_password, verify_password
from app.database.repositories.common.user_repository import UserRepository
from app.schemas.common.base import Message
from app.schemas.common.user import (
    InvitationAccept,
    InvitationInfo,
    LoginRequest,
    MeOut,
    PasswordChange,
    RefreshRequest,
    TokenResponse,
)
from app.services.common.audit_service import AuditService
from app.services.common.invitation_service import InvitationService


router = APIRouter(prefix="/auth", tags=["Authentification"])


@router.post(
    "/login",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit(10, "login"))],
    responses=error_responses(401, 423),
)
async def login(payload: LoginRequest, request: Request, session: DbSession) -> dict:
    """Ouvre une session avec e-mail et mot de passe (10 tentatives par minute et par IP au plus).

    \f

    Args:
        payload: identifiants.
        request: requête en cours (adresse IP).
        session: session de base de données de la requête.

    Returns:
        Les jetons d'accès et de rafraîchissement.
    """
    user = await authenticate(session, payload.email, payload.password, client_ip(request))
    return issue_tokens(user)


@router.get(
    "/invitation",
    response_model=InvitationInfo,
    dependencies=[Depends(rate_limit(10, "invitation"))],
    responses=error_responses(404),
)
async def get_invitation(token: str, session: DbSession) -> dict:
    """Vérifie un lien d'invitation et dit à qui il est destiné (public, 10 appels par minute et par IP au plus).

    \f

    Args:
        token: jeton du lien reçu par email.
        session: session de base de données de la requête.

    Returns:
        L'e-mail et le nom de la personne invitée.

    Raises:
        InvalidInvitationError: lien inconnu, périmé ou déjà utilisé (code `invitation_invalide`).
    """
    user = await InvitationService(session).get_valid_user(token)
    return {"email": user.email, "full_name": user.full_name}


@router.post(
    "/invitation/accept",
    response_model=TokenResponse,
    dependencies=[Depends(rate_limit(10, "invitation"))],
    responses=error_responses(404),
)
async def accept_invitation(payload: InvitationAccept, request: Request, session: DbSession) -> dict:
    """Enregistre le mot de passe choisi et ouvre la session (même réponse que la connexion).

    \f

    Args:
        payload: jeton du lien et mot de passe choisi.
        request: requête en cours (adresse IP).
        session: session de base de données de la requête.

    Returns:
        Les jetons d'accès et de rafraîchissement.

    Raises:
        InvalidInvitationError: lien inconnu, périmé ou déjà utilisé (code `invitation_invalide`).
    """
    user = await InvitationService(session).accept(payload.token, payload.password, client_ip(request))
    return issue_tokens(user)


@router.post(
    "/login/form",
    response_model=TokenResponse,
    response_model_by_alias=False,  # Swagger lit 'access_token' (norme OAuth2), pas 'accessToken'
    include_in_schema=False,
    dependencies=[Depends(rate_limit(10, "login"))],
)
async def login_form(
    form: Annotated[OAuth2PasswordRequestForm, Depends()], request: Request, session: DbSession
) -> dict:
    """Variante formulaire OAuth2 de la connexion (bouton « Authorize » de Swagger).

    \f

    Args:
        form: identifiants du formulaire OAuth2.
        request: requête en cours (adresse IP).
        session: session de base de données de la requête.

    Returns:
        Les jetons d'accès et de rafraîchissement.
    """
    user = await authenticate(session, form.username, form.password, client_ip(request))
    return issue_tokens(user)


@router.post("/refresh", response_model=TokenResponse, responses=error_responses(401))
async def refresh(payload: RefreshRequest, session: DbSession) -> dict:
    """Émet de nouveaux jetons à partir du jeton de rafraîchissement.

    \f

    Args:
        payload: jeton de rafraîchissement.
        session: session de base de données de la requête.

    Returns:
        Les nouveaux jetons.
    """
    current = await resolve_user_from_token(session, payload.refresh_token, expected_type="refresh")
    user = await UserRepository(session).get_or_404(current.id)
    return issue_tokens(user)


@router.get("/me", response_model=MeOut, responses=error_responses(401))
async def me(user: CurrentUser, session: DbSession) -> dict:
    """Renvoie le profil et les permissions de l'utilisateur connecté.

    \f

    Args:
        user: utilisateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Le profil et la liste triée des permissions.
    """
    db_user = await UserRepository(session).get_or_404(user.id)
    profile = MeOut.model_validate(db_user, from_attributes=True)
    return {**profile.model_dump(), "permissions": sorted(user.permissions)}


@router.post("/change-password", response_model=Message, responses=error_responses(401))
async def change_password(payload: PasswordChange, user: CurrentUser, session: DbSession) -> Message:
    """Change le mot de passe de l'utilisateur connecté.

    \f

    Args:
        payload: mot de passe actuel et nouveau mot de passe.
        user: utilisateur authentifié.
        session: session de base de données de la requête.

    Returns:
        Un message de confirmation.

    Raises:
        AuthenticationError: mot de passe actuel incorrect.
    """
    db_user = await UserRepository(session).get_or_404(user.id)
    if db_user.hashed_password is None or not verify_password(payload.current_password, db_user.hashed_password):
        raise AuthenticationError("Mot de passe actuel incorrect.")
    db_user.hashed_password = hash_password(payload.new_password)
    await AuditService(session).log(
        actor=user.full_name,
        actor_id=user.id,
        action=AuditAction.UPDATE,
        module="Sécurité",
        resource="Mot de passe",
        level=LogLevel.WARNING,
        ip_address=user.ip,
    )
    return Message(message="Mot de passe modifié.")
