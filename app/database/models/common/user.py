"""Ce fichier sert à définir la table des comptes du back-office (les contributeurs de l'application n'en ont pas)."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin, new_id


class User(TimestampMixin, Base):
    """Compte d'un membre de l'équipe Koumakaan (linguiste, analyste, administrateur) ; mot de passe stocké haché (Argon2)."""

    __tablename__ = "users"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(150))
    hashed_password: Mapped[str | None] = mapped_column(String(255))  # None until the invited person sets it
    role_id: Mapped[int] = mapped_column(ForeignKey("roles.id"))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    failed_login_count: Mapped[int] = mapped_column(Integer, default=0)
    last_failed_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_ip: Mapped[str | None] = mapped_column(String(64))

    role = relationship("Role", back_populates="users", lazy="joined")

    @property
    def invitation_pending(self) -> bool:
        """Vrai tant que la personne invitée n'a pas choisi son mot de passe."""
        return self.hashed_password is None

    @property
    def role_name(self) -> str:
        """Nom du rôle de l'utilisateur (chaîne vide si non chargé)."""
        return self.role.name if self.role else ""
