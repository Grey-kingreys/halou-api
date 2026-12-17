"""Ce fichier sert à définir les consignes : ce que l'application demande de dire, sans rien à lire."""

from sqlalchemy import ForeignKey, Integer, String, Text, func, select
from sqlalchemy.orm import Mapped, column_property, mapped_column

from app.core.constants import ContentStatus, RecordingStatus
from app.database.base import Base, TimestampMixin, new_id
from app.database.models.collection.recording import Recording


class Prompt(TimestampMixin, Base):
    """Consigne vocale (écouter-répéter, décrire une image, répondre, parole libre)."""

    __tablename__ = "prompts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    language_code: Mapped[str] = mapped_column(ForeignKey("languages.code"), index=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    theme: Mapped[str] = mapped_column(String(32), index=True)
    # Spoken instruction, optional: without it, the voice guide `consigne_mission` of the language is played instead.
    audio_url: Mapped[str | None] = mapped_column(String(500))
    image_url: Mapped[str | None] = mapped_column(String(500))  # obligatoire pour « décrire une image »
    text_native: Mapped[str | None] = mapped_column(Text)  # phrase dans la langue (pour les linguistes, jamais exigée)
    text_fr: Mapped[str | None] = mapped_column(Text)  # traduction française
    # Word and sentence hidden behind an image prompt (required to publish one). They are the training labels of the
    # voices recorded on it; text_fr above is the instruction or translation, a different role.
    word_fr: Mapped[str | None] = mapped_column(String(80))
    sentence_fr: Mapped[str | None] = mapped_column(Text)
    target_recordings: Mapped[int] = mapped_column(Integer, default=50)  # voix différentes visées
    recordings_count: Mapped[int] = mapped_column(Integer, default=0)  # voix reçues, validées ou non
    # Voices in status "valide" on this prompt (D45): the quota target_recordings counts these, not received voices.
    # Computed, so a voice rejected by a linguist or withdrawn leaves the count with no counter to keep in sync.
    validated_count: Mapped[int] = column_property(
        select(func.count(Recording.id))
        .where(Recording.prompt_id == id, Recording.status == RecordingStatus.VALIDATED)
        .correlate_except(Recording)
        .scalar_subquery(),
        deferred=False,
    )
    status: Mapped[str] = mapped_column(String(20), default=ContentStatus.DRAFT, index=True)
    # Campaign that funds this mission, if any: the campaign progress then counts the voices of its missions
    campaign_id: Mapped[str | None] = mapped_column(ForeignKey("campaigns.id", ondelete="SET NULL"), index=True)
    created_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    updated_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
