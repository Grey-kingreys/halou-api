"""Ce fichier sert à définir les enregistrements de voix et les écoutes de validation."""

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import RecordingStatus
from app.database.base import Base, TimestampMixin, utcnow


class Recording(TimestampMixin, Base):
    """Voix envoyée par un téléphone. L'identifiant est créé par le téléphone : un renvoi ne crée pas de doublon.

    Le profil du locuteur (âge, genre, région) est figé au moment de l'enregistrement : le jeu de données reste
    exact même si la personne modifie son profil ensuite.
    """

    __tablename__ = "recordings"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # UUID créé hors connexion par le téléphone
    contributor_id: Mapped[str] = mapped_column(ForeignKey("contributors.id", ondelete="CASCADE"), index=True)
    prompt_id: Mapped[str | None] = mapped_column(ForeignKey("prompts.id", ondelete="SET NULL"), index=True)
    language_code: Mapped[str] = mapped_column(ForeignKey("languages.code"), index=True)
    status: Mapped[str] = mapped_column(String(16), default=RecordingStatus.PENDING, index=True)
    audio_path: Mapped[str | None] = mapped_column(String(500))  # relatif à RECORDINGS_ROOT ; None une fois retiré
    mime_type: Mapped[str] = mapped_column(String(64))
    size_bytes: Mapped[int] = mapped_column(Integer)
    duration_ms: Mapped[int] = mapped_column(Integer)
    checksum_sha256: Mapped[str] = mapped_column(String(64))
    level_dbfs: Mapped[float | None] = mapped_column(Float)  # niveau sonore mesuré par le téléphone (MOB-02)
    attempts: Mapped[int] = mapped_column(Integer, default=1)  # essais avant de garder (SIM-07)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))  # heure du téléphone
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    speaker_age_range: Mapped[str | None] = mapped_column(String(16))
    speaker_gender: Mapped[str | None] = mapped_column(String(16))
    speaker_region: Mapped[str | None] = mapped_column(String(32))
    speaker_dialect: Mapped[str | None] = mapped_column(String(80))
    votes_yes: Mapped[int] = mapped_column(Integer, default=0)
    votes_no: Mapped[int] = mapped_column(Integer, default=0)
    transcription: Mapped[str | None] = mapped_column(Text)
    reviewed_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    review_note: Mapped[str | None] = mapped_column(String(500))

    prompt = relationship("Prompt", lazy="joined")


class Validation(Base):
    """Écoute d'un enregistrement par un autre contributeur : « oui, c'est bien dit » ou « non » et pourquoi."""

    __tablename__ = "validations"
    __table_args__ = (UniqueConstraint("recording_id", "contributor_id", name="one_vote_per_listener"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True)  # UUID créé par le téléphone
    recording_id: Mapped[str] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    contributor_id: Mapped[str] = mapped_column(ForeignKey("contributors.id", ondelete="CASCADE"), index=True)
    vote: Mapped[str] = mapped_column(String(8))
    reason: Mapped[str | None] = mapped_column(String(32))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
