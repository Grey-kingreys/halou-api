"""Ce fichier sert à définir les contributeurs : un téléphone, un profil choisi par icônes, aucun compte."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import ContributorMode
from app.core.contact import mask_email, mask_phone
from app.database.base import Base, TimestampMixin, new_id


class Contributor(TimestampMixin, Base):
    """Personne qui prête sa voix. Pseudonyme : ni nom, ni téléphone, ni e-mail.

    Le téléphone s'identifie par un jeton d'appareil (`X-Device-Token`) dont seule l'empreinte SHA-256 est gardée.
    """

    __tablename__ = "contributors"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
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
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), index=True)

    account = relationship("Account", lazy="joined")

    @property
    def mode(self) -> ContributorMode:
        """Challenger dès que le téléphone est rattaché à un compte confirmé, simple sinon."""
        return ContributorMode.CHALLENGER if self.account_id else ContributorMode.SIMPLE

    @property
    def name(self) -> str | None:
        """Nom du compte Challenger, ou None."""
        return self.account.display_name if self.account else None

    @property
    def profile_complete(self) -> bool:
        """Vrai si le compte Challenger a son profil complet (nom, âge, genre, région)."""
        return bool(self.account and self.account.profile_complete)

    @property
    def phone_masked(self) -> str | None:
        """Numéro du compte, masqué (+224*******12), ou None."""
        return mask_phone(self.account.phone) if self.account and self.account.phone else None

    @property
    def email_masked(self) -> str | None:
        """Email du compte, masquée (j***@kumakaan.gn), ou None."""
        return mask_email(self.account.email) if self.account and self.account.email else None
