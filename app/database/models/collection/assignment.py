"""Ce fichier sert à définir les réservations de missions (API-03) : un lot réservé à un contributeur 48 heures."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, utcnow


class Assignment(Base):
    """Mission réservée à un contributeur dans une langue, jusqu'à `expires_at`.

    Tant qu'elle court, la réservation compte dans le quota : une mission à 5 voix n'est pas confiée à 50
    personnes en même temps. Rendue (voix reçue) ou expirée, elle libère sa place. La contrainte d'unicité
    garantit API-02 : la même mission n'est jamais confiée deux fois à la même personne dans la même langue.
    """

    __tablename__ = "assignments"
    __table_args__ = (UniqueConstraint("prompt_id", "language_code", "contributor_id", name="once_per_contributor"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    prompt_id: Mapped[str] = mapped_column(ForeignKey("prompts.id", ondelete="CASCADE"), index=True)
    language_code: Mapped[str] = mapped_column(ForeignKey("languages.code"), index=True)
    contributor_id: Mapped[str] = mapped_column(ForeignKey("contributors.id", ondelete="CASCADE"), index=True)
    reserved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    recording_id: Mapped[str | None] = mapped_column(String(36))
