"""Ce fichier sert à définir la table du journal d'audit (qui a publié, modifié ou exporté quoi)."""

from datetime import datetime

from sqlalchemy import DateTime, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import LogLevel
from app.database.base import Base, JSONType, utcnow


class AuditLog(Base):
    """Entrée immuable du journal d'activité du back-office."""

    __tablename__ = "audit_logs"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # ex. « LG-9F12AB »
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
    actor: Mapped[str] = mapped_column(String(150), index=True)  # nom affiché, ou « Système »
    actor_id: Mapped[str | None] = mapped_column(String(36))
    action: Mapped[str] = mapped_column(String(64))  # Création, Publication, Export…
    module: Mapped[str] = mapped_column(String(64), index=True)  # Consignes, Enregistrements, Sécurité…
    resource: Mapped[str | None] = mapped_column(String(160))
    result: Mapped[str] = mapped_column(String(32), default="Succès")  # Succès | Échec
    level: Mapped[str] = mapped_column(String(32), default=LogLevel.INFO)
    ip_address: Mapped[str | None] = mapped_column(String(64))
    correlation_id: Mapped[str | None] = mapped_column(String(64))
    details: Mapped[dict] = mapped_column(JSONType, default=dict)
