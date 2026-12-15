"""Ce fichier sert à définir les langues collectées et leurs guides vocaux."""

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base, TimestampMixin


class Language(TimestampMixin, Base):
    """Langue collectée (code ISO 639-3 : fuf = Pular, sus = Soussou, emk = Malinké)."""

    __tablename__ = "languages"

    code: Mapped[str] = mapped_column(String(8), primary_key=True)
    name: Mapped[str] = mapped_column(String(80))  # nom en français : « Pular »
    native_name: Mapped[str] = mapped_column(String(80))  # nom dans la langue : « Pulaar »
    color: Mapped[str] = mapped_column(String(16), default="#2E7D32")  # couleur du gros bouton
    name_audio_url: Mapped[str | None] = mapped_column(String(500))  # le nom de la langue, dit dans la langue
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    voice_guides = relationship("VoiceGuide", back_populates="language", cascade="all, delete-orphan")


class VoiceGuide(TimestampMixin, Base):
    """Phrase que l'application dit à voix haute dans une langue (« Appuyez sur le micro et parlez »)."""

    __tablename__ = "voice_guides"
    __table_args__ = (UniqueConstraint("language_code", "key", name="language_key"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    language_code: Mapped[str] = mapped_column(ForeignKey("languages.code", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(64))  # voir app/core/constants.VOICE_GUIDE_KEYS
    audio_url: Mapped[str] = mapped_column(String(500))
    transcript: Mapped[str | None] = mapped_column(Text)  # texte dit, pour les linguistes

    language = relationship("Language", back_populates="voice_guides")
