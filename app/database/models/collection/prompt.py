"""Ce fichier sert à définir les missions : une image et une consigne audio par langue, sans rien à lire."""

from sqlalchemy import ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import ContentStatus
from app.database.base import Base, TimestampMixin, new_id


class Prompt(TimestampMixin, Base):
    """Mission (WEB-03), par exemple « Dites ce que vous voyez » ou « Répétez cette phrase ».

    Une mission est commune aux langues : son image et son texte français de référence sont partagés, sa
    consigne audio et son compteur de voix sont propres à chaque langue (`PromptAudio`).
    """

    __tablename__ = "prompts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    theme: Mapped[str] = mapped_column(String(32), index=True)
    image_url: Mapped[str | None] = mapped_column(String(500))  # obligatoire pour « décrire une image »
    text_fr: Mapped[str | None] = mapped_column(Text)  # référence française (back-office, traduction)
    quota: Mapped[int] = mapped_column(Integer, default=5)  # API-01 : voix visées par langue
    status: Mapped[str] = mapped_column(String(20), default=ContentStatus.DRAFT, index=True)
    created_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))

    audios = relationship(
        "PromptAudio",
        back_populates="prompt",
        cascade="all, delete-orphan",
        lazy="selectin",
        order_by="PromptAudio.language_code",
    )

    def audio_for(self, language_code: str) -> "PromptAudio | None":
        """Consigne audio de la mission dans une langue, si elle existe."""
        return next((a for a in self.audios if a.language_code == language_code), None)


class PromptAudio(TimestampMixin, Base):
    """Consigne d'une mission dans une langue, et le nombre de voix reçues dans cette langue."""

    __tablename__ = "prompt_audios"
    __table_args__ = (UniqueConstraint("prompt_id", "language_code", name="prompt_language"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    prompt_id: Mapped[str] = mapped_column(ForeignKey("prompts.id", ondelete="CASCADE"), index=True)
    language_code: Mapped[str] = mapped_column(ForeignKey("languages.code"), index=True)
    audio_url: Mapped[str] = mapped_column(String(500))
    text_native: Mapped[str | None] = mapped_column(Text)  # phrase dans la langue (linguistes, jamais exigée)
    recordings_count: Mapped[int] = mapped_column(Integer, default=0)

    prompt = relationship("Prompt", back_populates="audios")
