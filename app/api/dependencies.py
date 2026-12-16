"""Ce fichier sert à fournir les dépendances FastAPI communes : session, utilisateur courant, permissions, pagination."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader, OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import AuthenticatedUser, resolve_user_from_token
from app.core.config import settings
from app.core.exceptions import AccountRequiredError, AuthenticationError, PermissionDeniedError
from app.core.permissions import Permission, has_permissions
from app.core.rate_limiting import client_ip
from app.database.models.collection.contributor import Contributor
from app.database.session import get_session
from app.schemas.common.base import PaginationParams


oauth2_scheme = OAuth2PasswordBearer(tokenUrl=f"{settings.API_V1_PREFIX}/auth/login/form", auto_error=False)

DbSession = Annotated[AsyncSession, Depends(get_session)]


async def get_current_user(
    request: Request, session: DbSession, token: Annotated[str | None, Depends(oauth2_scheme)]
) -> AuthenticatedUser:
    """Résout l'utilisateur à partir du jeton Bearer de la requête.

    Args:
        request: requête en cours (l'identifiant utilisateur y est mémorisé pour les quotas et les logs).
        session: session de base de données de la requête.
        token: jeton d'accès extrait de l'en-tête Authorization.

    Returns:
        L'utilisateur authentifié et ses permissions.

    Raises:
        AuthenticationError: jeton absent, invalide ou expiré.
    """
    if not token:
        raise AuthenticationError()
    user = await resolve_user_from_token(session, token)
    user.ip = client_ip(request)
    request.state.user_id = user.id
    return user


CurrentUser = Annotated[AuthenticatedUser, Depends(get_current_user)]


def require(*permissions: Permission) -> Callable[..., Awaitable[AuthenticatedUser]]:
    """Fabrique une dépendance exigeant des permissions.

    Exemple : `Editor = Annotated[AuthenticatedUser, Depends(require(Permission.EVENTS_WRITE))]`.

    Args:
        *permissions: permissions toutes requises.

    Returns:
        La dépendance à déclarer sur la route.
    """

    async def _checker(user: CurrentUser) -> AuthenticatedUser:
        """Vérifie les permissions de l'utilisateur courant.

        Args:
            user: utilisateur authentifié.

        Returns:
            L'utilisateur, s'il dispose des permissions.

        Raises:
            PermissionDeniedError: permission manquante.
        """
        if not has_permissions(user.permissions, *permissions):
            raise PermissionDeniedError(details={"required": [str(p) for p in permissions]})
        return user

    return _checker


Pagination = Annotated[PaginationParams, Depends()]


# ---------------------------------------------------------------------------
# Contributeurs de l'application (jeton d'appareil, pas de compte)
# ---------------------------------------------------------------------------
device_token_header = APIKeyHeader(
    name="X-Device-Token", auto_error=False, description="Jeton remis par POST /api/v1/contributors."
)


async def get_current_contributor(
    request: Request, session: DbSession, token: Annotated[str | None, Depends(device_token_header)]
) -> Contributor:
    """Résout le contributeur à partir du jeton d'appareil.

    Args:
        request: requête en cours (l'identifiant sert de clé aux quotas).
        session: session de base de données de la requête.
        token: jeton d'appareil.

    Returns:
        Le contributeur actif.

    Raises:
        AuthenticationError: jeton absent, inconnu ou révoqué.
    """
    from app.services.collection.contributor_service import ContributorService

    contributor = await ContributorService(session).resolve(token)
    request.state.user_id = f"contributeur:{contributor.id}"
    return contributor


CurrentContributor = Annotated[Contributor, Depends(get_current_contributor)]


async def get_current_challenger(contributor: CurrentContributor) -> Contributor:
    """Exige un contributeur rattaché à un compte Challenger.

    Raises:
        AccountRequiredError: téléphone sans compte.
    """
    if not contributor.account_id:
        raise AccountRequiredError()
    return contributor


CurrentChallengerContributor = Annotated[Contributor, Depends(get_current_challenger)]
