"""Ce fichier sert à retrouver et invalider les invitations des comptes du back-office."""

from datetime import datetime

from sqlalchemy import select, update

from app.database.models.common.user_invitation import UserInvitation
from app.database.repositories.base import BaseRepository


class InvitationRepository(BaseRepository[UserInvitation]):
    """Accès aux invitations."""

    model = UserInvitation
    label = "Invitation"

    async def get_by_token_hash(self, token_hash: str) -> UserInvitation | None:
        """Recherche une invitation par l'empreinte de son jeton.

        Args:
            token_hash: empreinte SHA-256 (hexadécimal) du jeton.

        Returns:
            L'invitation, ou None.
        """
        result = await self.session.execute(select(UserInvitation).where(UserInvitation.token_hash == token_hash))
        return result.scalar_one_or_none()

    async def claim(self, token_hash: str, now: datetime) -> bool:
        """Consomme une invitation de façon atomique : une seule requête concurrente peut gagner.

        Args:
            token_hash: empreinte SHA-256 (hexadécimal) du jeton.
            now: instant de la consommation.

        Returns:
            True si cette requête a consommé l'invitation, False si elle l'était déjà.
        """
        result = await self.session.execute(
            update(UserInvitation)
            .where(UserInvitation.token_hash == token_hash, UserInvitation.consumed_at.is_(None))
            .values(consumed_at=now)
        )
        return result.rowcount == 1

    async def consume_pending(self, user_id: str, now: datetime) -> None:
        """Invalide les invitations encore ouvertes d'un compte.

        Args:
            user_id: identifiant du compte.
            now: instant de l'invalidation.
        """
        await self.session.execute(
            update(UserInvitation)
            .where(UserInvitation.user_id == user_id, UserInvitation.consumed_at.is_(None))
            .values(consumed_at=now)
        )
