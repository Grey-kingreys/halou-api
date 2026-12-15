"""Ce fichier sert à définir les contributeurs : un téléphone, un profil choisi par icônes, aucun compte."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import ContributorMode
from app.database.base import Base, TimestampMixin, new_id


class Contributor(TimestampMixin, Base):
    """Personne qui prête sa voix. Pseudonyme : ni nom, ni téléphone, ni e-mail.

    Le téléphone s'identifie par un jeton d'appareil (`X-Device-Token`) dont seule l'empreinte SHA-256 est gardée.
    """

    __tablename__ = "contributors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    mode: Mapped[str] = mapped_column(String(16), default=ContributorMode.SIMPLE, index=True)
    # Mode Challenger seulement (données personnelles, sur demande de la personne) :
    phone: Mapped[str | None] = mapped_column(String(20), unique=True)  # E.164, ex. +224620123456
    email: Mapped[str | None] = mapped_column(String(255), unique=True)
    account_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Téléphone rattaché à un compte Challenger ouvert ailleurs : son jeton agit au nom de ce compte (API-10)
    merged_into_id: Mapped[str | None] = mapped_column(ForeignKey("contributors.id", ondelete="SET NULL"), index=True)
    language_code: Mapped[str] = mapped_column(ForeignKey("languages.code"), index=True)
    age_range: Mapped[str | None] = mapped_column(String(16), index=True)
    gender: Mapped[str | None] = mapped_column(String(16), index=True)
    region: Mapped[str | None] = mapped_column(String(32), index=True)
    dialect: Mapped[str | None] = mapped_column(String(80))  # variante locale, ex. « Labé », si la personne la donne
    consent_method: Mapped[str] = mapped_column(String(16))
    consent_version: Mapped[str] = mapped_column(String(16))
    consent_given_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consent_audio_path: Mapped[str | None] = mapped_column(String(500))  # « oui » enregistré (consentement vocal)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    withdrawn_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    app_version: Mapped[str | None] = mapped_column(String(32))
