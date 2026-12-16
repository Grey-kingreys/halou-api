"""Ce fichier sert à définir les comptes Challenger, leurs codes de confirmation et les points gagnés."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base, TimestampMixin, new_id, utcnow


class Account(TimestampMixin, Base):
    """Compte Challenger : un numéro de téléphone, une adresse email, ou les deux, partagé par un ou plusieurs téléphones.

    Un numéro ou une email n'appartient qu'à un seul compte. Les contributeurs (téléphones) rattachés à un compte
    gardent chacun leurs enregistrements ; les points et la série de jours se calculent sur tout le compte.
    """

    __tablename__ = "accounts"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    phone: Mapped[str | None] = mapped_column(String(20), unique=True)  # format international, ex. +224620000000
    email: Mapped[str | None] = mapped_column(String(254), unique=True)  # en minuscules
    display_name: Mapped[str | None] = mapped_column(String(80))  # nom de la personne, saisi une fois
    age_range: Mapped[str | None] = mapped_column(String(16))  # profil suivi par la personne sur tous ses téléphones
    gender: Mapped[str | None] = mapped_column(String(16))
    region: Mapped[str | None] = mapped_column(String(32))

    @property
    def profile_complete(self) -> bool:
        """Vrai quand le nom, la tranche d'âge, le genre et la région sont connus."""
        return bool(self.display_name and self.age_range and self.gender and self.region)


class VerificationCode(Base):
    """Code à 6 chiffres envoyé pour confirmer un numéro ou une email. Seule son empreinte HMAC est gardée."""

    __tablename__ = "verification_codes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    contributor_id: Mapped[str] = mapped_column(ForeignKey("contributors.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(8))
    target: Mapped[str] = mapped_column(String(254), index=True)  # numéro ou email normalisé
    code_hash: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class PointEntry(Base):
    """Ligne de points gagnée quand un enregistrement est validé (une par personne, par voix et par origine).

    A line linked to an exchange request instead of a voice debits the points spent (negative) or gives them back
    when the request is refused: one line of each kind at most per request.
    """

    __tablename__ = "point_entries"
    __table_args__ = (
        UniqueConstraint("recording_id", "contributor_id", "kind", name="one_credit_per_source"),
        UniqueConstraint("redemption_id", "kind", name="one_entry_per_redemption"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    contributor_id: Mapped[str] = mapped_column(ForeignKey("contributors.id", ondelete="CASCADE"), index=True)
    recording_id: Mapped[str | None] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    redemption_id: Mapped[str | None] = mapped_column(ForeignKey("redemptions.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    points: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
