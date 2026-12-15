"""Ce fichier sert à rechercher les comptes du back-office et les rôles."""

from sqlalchemy import func, select

from app.database.models.common.role import Role
from app.database.models.common.user import User
from app.database.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    """Accès aux comptes du back-office."""

    model = User
    label = "Utilisateur"

    async def get_by_email(self, email: str) -> User | None:
        """Recherche un compte par e-mail (insensible à la casse).

        Args:
            email: adresse e-mail.

        Returns:
            Le compte, ou None.
        """
        result = await self.session.execute(select(User).where(User.email == email.strip().lower()))
        return result.unique().scalar_one_or_none()

    async def count_active_with_role(self, role_name: str) -> int:
        """Compte les comptes actifs d'un rôle (ex. : il doit toujours rester un super-administrateur).

        Args:
            role_name: nom du rôle.

        Returns:
            Le nombre de comptes actifs ayant ce rôle.
        """
        stmt = select(func.count()).select_from(User).join(Role).where(User.is_active.is_(True), Role.name == role_name)
        return int((await self.session.execute(stmt)).scalar_one())


class RoleRepository(BaseRepository[Role]):
    """Accès aux rôles."""

    model = Role
    label = "Rôle"

    async def get_by_name(self, name: str) -> Role | None:
        """Recherche un rôle par son nom.

        Args:
            name: nom du rôle (ex. « Linguiste »).

        Returns:
            Le rôle, ou None.
        """
        result = await self.session.execute(select(Role).where(Role.name == name))
        return result.scalar_one_or_none()

    async def get_by_name_insensitive(self, name: str) -> Role | None:
        """Recherche un rôle par son nom, sans tenir compte de la casse (évite « linguiste » à côté de « Linguiste »).

        Args:
            name: nom du rôle.

        Returns:
            Le rôle, ou None.
        """
        # Comparaison en Python : SQLite ne met pas en minuscules les lettres accentuées (« É »), et il y a
        # au plus une poignée de rôles.
        wanted = name.strip().casefold()
        roles = (await self.session.execute(select(Role))).scalars().all()
        return next((role for role in roles if role.name.casefold() == wanted), None)

    async def users_count_by_role(self) -> dict[int, int]:
        """Compte les comptes de chaque rôle, actifs ou non.

        Returns:
            {identifiant du rôle: nombre de comptes} ; un rôle sans compte est absent.
        """
        stmt = select(User.role_id, func.count()).group_by(User.role_id)
        return {role_id: int(count) for role_id, count in (await self.session.execute(stmt)).all()}
