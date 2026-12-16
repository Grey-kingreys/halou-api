"""Ce fichier sert à inviter un compte du back-office : jeton à usage unique, email, choix du mot de passe."""

import hashlib
import secrets
from datetime import timedelta

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import authenticate
from app.core.config import settings
from app.core.constants import AuditAction
from app.core.exceptions import ConflictError, IntegrationError, InvalidInvitationError
from app.core.logging import get_logger
from app.core.mailer import send_email
from app.core.security import hash_password
from app.database.base import as_utc, utcnow
from app.database.models.common.user import User
from app.database.repositories.common.invitation_repository import InvitationRepository
from app.database.repositories.common.user_repository import UserRepository
from app.services.common.audit_service import AuditService


logger = get_logger(__name__)

INVITATION_TTL_HOURS = 72


def _hash_token(token: str) -> str:
    """Calcule l'empreinte SHA-256 d'un jeton d'invitation."""
    return hashlib.sha256(token.encode()).hexdigest()


class InvitationService:
    """Création, renvoi et acceptation des invitations."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service.

        Args:
            session: session de base de données de la requête.
        """
        self.session = session
        self.invitations = InvitationRepository(session)

    async def invite(self, user: User, *, actor: str, actor_id: str, ip: str | None, resent: bool = False) -> bool:
        """Crée une invitation (les précédentes deviennent invalides) et envoie l'email.

        Args:
            user: compte invité (sans mot de passe).
            actor: nom de l'administrateur (journal d'audit).
            actor_id: identifiant de l'administrateur.
            ip: adresse IP de la requête.
            resent: vrai si c'est un renvoi.

        Returns:
            Vrai si l'email est parti, faux sinon (le compte et l'invitation existent quand même).
        """
        now = utcnow()
        await self.invitations.consume_pending(user.id, now)
        token = secrets.token_urlsafe(32)
        await self.invitations.create(
            user_id=user.id,
            token_hash=_hash_token(token),
            expires_at=now + timedelta(hours=INVITATION_TTL_HOURS),
            created_at=now,
        )
        await AuditService(self.session).log(
            actor=actor,
            actor_id=actor_id,
            action=AuditAction.UPDATE if resent else AuditAction.CREATE,
            module="Comptes",
            resource=user.email,
            ip_address=ip,
            details={"invitation": "renvoyée" if resent else "créée"},
        )
        link = f"{settings.ADMIN_WEB_URL}/invitation?token={token}"
        try:
            await send_email(
                user.email,
                "Votre accès à Koumakaan",
                f"Bonjour {user.full_name},\n\n"
                f"Un compte Koumakaan a été créé pour vous, avec le rôle « {user.role_name} ».\n"
                f"Pour choisir votre mot de passe et vous connecter, ouvrez ce lien :\n{link}\n\n"
                f"Ce lien est valable {INVITATION_TTL_HOURS} heures et ne peut servir qu'une fois.\n"
                "Si vous n'attendiez pas ce message, ignorez-le : rien ne se passera.\n",
            )
        except IntegrationError:
            logger.warning("invitation_email_non_envoye", user_id=user.id)
            return False
        return True

    async def resend(self, user: User, *, actor: str, actor_id: str, ip: str | None) -> bool:
        """Renvoie une invitation.

        Args:
            user: compte concerné.
            actor: nom de l'administrateur.
            actor_id: identifiant de l'administrateur.
            ip: adresse IP de la requête.

        Returns:
            Vrai si l'email est parti.

        Raises:
            ConflictError: la personne a déjà choisi son mot de passe.
        """
        if not user.invitation_pending:
            raise ConflictError("Cette personne a déjà choisi son mot de passe.")
        return await self.invite(user, actor=actor, actor_id=actor_id, ip=ip, resent=True)

    async def get_valid_user(self, token: str) -> User:
        """Retrouve le compte d'un lien d'invitation encore valable.

        Args:
            token: jeton reçu par email.

        Returns:
            Le compte invité.

        Raises:
            InvalidInvitationError: jeton inconnu, utilisé, périmé, ou compte désactivé ou déjà activé.
        """
        invitation = await self.invitations.get_by_token_hash(_hash_token(token))
        if invitation is None or invitation.consumed_at is not None or as_utc(invitation.expires_at) <= utcnow():
            raise InvalidInvitationError()
        user = await UserRepository(self.session).get(invitation.user_id)
        if user is None or not user.is_active or not user.invitation_pending:
            raise InvalidInvitationError()
        return user

    async def accept(self, token: str, password: str, ip: str | None) -> User:
        """Enregistre le mot de passe choisi, consomme le lien et ouvre la session (même chemin que la connexion).

        Args:
            token: jeton reçu par email.
            password: mot de passe choisi (déjà validé par le schéma).
            ip: adresse IP de la requête.

        Returns:
            Le compte connecté.

        Raises:
            InvalidInvitationError: lien invalide.
        """
        user = await self.get_valid_user(token)
        now = utcnow()
        # Two simultaneous requests with the same link: only the one that consumes it goes on.
        if not await self.invitations.claim(_hash_token(token), now):
            raise InvalidInvitationError()
        user.hashed_password = hash_password(password)
        await self.invitations.consume_pending(user.id, now)
        await AuditService(self.session).log(
            actor=user.full_name,
            actor_id=user.id,
            action=AuditAction.UPDATE,
            module="Comptes",
            resource=user.email,
            ip_address=ip,
            details={"invitation": "acceptée"},
        )
        return await authenticate(self.session, user.email, password, ip)
