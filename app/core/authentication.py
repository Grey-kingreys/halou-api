"""Ce fichier sert à authentifier les comptes du back-office et à émettre / vérifier leurs jetons."""

from dataclasses import dataclass, field
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import AuditAction, LogLevel
from app.core.exceptions import AccountLockedError, AuthenticationError
from app.core.logging import get_logger
from app.core.permissions import permissions_for_role
from app.core.security import create_token, decode_token, dummy_verify, verify_password
from app.database.base import as_utc, utcnow
from app.database.models.common.user import User
from app.database.repositories.common.user_repository import UserRepository


logger = get_logger(__name__)


@dataclass
class AuthenticatedUser:
    """Utilisateur courant tel que vu par les routes.

    Attributes:
        id: identifiant du compte.
        email: adresse e-mail de connexion.
        full_name: nom affiché (utilisé dans le journal d'audit).
        role: nom du rôle (ex. « Linguiste »).
        permissions: permissions effectives (rôle + ajustements).
        ip: adresse IP de la requête (journal d'audit).
    """

    id: str
    email: str
    full_name: str
    role: str
    permissions: set[str] = field(default_factory=set)
    ip: str | None = None

    def can(self, permission: str) -> bool:
        """Indique si l'utilisateur dispose d'une permission.

        Args:
            permission: permission recherchée (ex. « events:publish »).

        Returns:
            True si la permission fait partie des permissions effectives.
        """
        return permission in self.permissions


async def authenticate(session: AsyncSession, email: str, password: str, ip: str | None = None) -> User:
    """Vérifie les identifiants, applique le verrouillage après échecs et trace la tentative.

    Après LOGIN_MAX_FAILURES échecs rapprochés, le compte est verrouillé LOGIN_LOCK_MINUTES minutes.
    Un échec survenu plus de LOGIN_FAILURE_WINDOW_MINUTES minutes après le précédent repart de zéro.
    Le message d'erreur reste volontairement générique (pas d'indice sur l'existence du compte).

    Args:
        session: session de base de données de la requête.
        email: adresse e-mail saisie.
        password: mot de passe en clair saisi.
        ip: adresse IP du client (journal d'audit).

    Returns:
        Le compte authentifié.

    Raises:
        AccountLockedError: compte verrouillé temporairement.
        AuthenticationError: identifiants invalides ou compte désactivé.
    """
    from app.services.common.audit_service import AuditService  # import local : évite un cycle

    audit = AuditService(session)
    user = await UserRepository(session).get_by_email(email)
    now = utcnow()

    locked_until = as_utc(user.locked_until) if user is not None else None
    if locked_until is not None and locked_until > now:
        raise AccountLockedError()

    if user is None:
        dummy_verify()  # même durée de réponse qu'un compte existant
    if user is not None and user.hashed_password is None:
        dummy_verify()  # invited account without password yet: same answer and timing as a wrong password
    if (
        user is None
        or not user.is_active
        or user.hashed_password is None
        or not verify_password(password, user.hashed_password)
    ):
        if user is not None:
            last_failure = as_utc(user.last_failed_login_at)
            # Échecs anciens oubliés : quelques fautes de frappe dans le mois ne verrouillent pas le compte
            if last_failure is None or now - last_failure > timedelta(minutes=settings.LOGIN_FAILURE_WINDOW_MINUTES):
                user.failed_login_count = 0
            user.failed_login_count += 1
            user.last_failed_login_at = now
            if user.failed_login_count >= settings.LOGIN_MAX_FAILURES:
                user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
                user.failed_login_count = 0
        await audit.log(
            actor=email,
            action=AuditAction.LOGIN,
            module="Sécurité",
            resource="Back-office",
            result="Échec",
            level=LogLevel.WARNING,
            ip_address=ip,
        )
        logger.warning("connexion_refusee", ip=ip)
        # La transaction de la requête est annulée par l'erreur : on valide le compteur d'échecs avant
        await session.commit()
        raise AuthenticationError("Identifiants invalides.")

    user.failed_login_count = 0
    user.last_failed_login_at = None
    user.locked_until = None
    user.last_login_at = now
    user.last_login_ip = ip
    await audit.log(
        actor=user.full_name,
        actor_id=user.id,
        action=AuditAction.LOGIN,
        module="Sécurité",
        resource="Back-office",
        ip_address=ip,
    )
    return user


def issue_tokens(user: User) -> dict[str, str | int]:
    """Génère le couple de jetons d'un compte authentifié.

    Args:
        user: compte authentifié.

    Returns:
        Jeton d'accès, jeton de rafraîchissement, type de jeton et durée de validité (secondes).
    """
    claims = {"role": user.role_name, "name": user.full_name}
    return {
        "access_token": create_token(user.id, "access", claims),
        "refresh_token": create_token(user.id, "refresh"),
        "token_type": "bearer",
        "expires_in": 60 * settings.ACCESS_TOKEN_EXPIRE_MINUTES,
    }


async def resolve_user_from_token(
    session: AsyncSession, token: str, expected_type: str = "access"
) -> AuthenticatedUser:
    """Retrouve le compte actif correspondant à un jeton.

    Args:
        session: session de base de données de la requête.
        token: jeton JWT reçu.
        expected_type: type de jeton attendu (« access » ou « refresh »).

    Returns:
        L'utilisateur et ses permissions effectives.

    Raises:
        AuthenticationError: jeton invalide ou expiré, compte introuvable ou désactivé.
    """
    payload = decode_token(token, expected_type)  # type: ignore[arg-type]
    user = await UserRepository(session).get(payload["sub"])
    if user is None or not user.is_active:
        raise AuthenticationError("Compte introuvable ou désactivé.")
    perms = permissions_for_role(user.role_name, user.role.permission_overrides if user.role else None)
    return AuthenticatedUser(
        id=user.id, email=user.email, full_name=user.full_name, role=user.role_name, permissions=perms
    )
