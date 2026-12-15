"""Ce fichier sert à définir le journal des points (CHA-05 à CHA-07) et les codes de confirmation (API-09)."""

from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import RewardStatus
from app.database.base import Base, new_id, utcnow


class RewardEvent(Base):
    """Points gagnés, d'abord « en attente », puis confirmés ou annulés quand la voix est jugée (API-11).

    Toujours rattachés à une voix : une voix validée confirme ses 10 points et le bonus de série qu'elle a
    apporté ; ses auditeurs d'accord avec la décision gagnent 2 points, les autres rien. Envoyer du bruit ou
    voter au hasard ne rapporte donc rien.
    """

    __tablename__ = "reward_events"
    __table_args__ = (UniqueConstraint("kind", "recording_id", "contributor_id", name="one_per_kind"),)

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    contributor_id: Mapped[str] = mapped_column(ForeignKey("contributors.id", ondelete="CASCADE"), index=True)
    recording_id: Mapped[str] = mapped_column(ForeignKey("recordings.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    points: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default=RewardStatus.PENDING, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class VerificationCode(Base):
    """Code à 6 chiffres envoyé par SMS ou e-mail pour ouvrir un compte Challenger.

    Seule l'empreinte HMAC du code est gardée ; il expire, et le nombre d'essais est limité.
    """

    __tablename__ = "verification_codes"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    contributor_id: Mapped[str] = mapped_column(ForeignKey("contributors.id", ondelete="CASCADE"), index=True)
    channel: Mapped[str] = mapped_column(String(8))
    destination: Mapped[str] = mapped_column(String(255), index=True)
    code_hash: Mapped[str] = mapped_column(String(64))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    consumed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)
