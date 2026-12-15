"""Ce fichier sert à définir la table des rôles du back-office."""

from sqlalchemy import String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, JSONType, TimestampMixin


class Role(TimestampMixin, Base):
    """Rôle du back-office et ses ajustements de permissions."""

    __tablename__ = "roles"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    description: Mapped[str | None] = mapped_column(String(255))
    # {"news:publish": false, ...} — surcharge des permissions par défaut du rôle
    permission_overrides: Mapped[dict] = mapped_column(JSONType, default=dict)

    users = relationship("User", back_populates="role")
