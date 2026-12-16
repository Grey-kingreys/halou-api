"""Reward offers that contributors can get for their points, and their exchange requests."""

from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.constants import RedemptionStatus
from app.core.contact import mask_phone
from app.database.base import Base, TimestampMixin, new_id


class RewardOffer(TimestampMixin, Base):
    """What a Challenger can get for points: phone credit, data, or something else.

    An inactive offer is hidden from contributors but kept, so that past exchanges still point to it. `stock` is
    the number of exchanges still possible; None means unlimited.
    """

    __tablename__ = "reward_offers"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    title: Mapped[str] = mapped_column(String(120))
    kind: Mapped[str] = mapped_column(String(16))
    operator: Mapped[str | None] = mapped_column(String(16))
    cost_points: Mapped[int] = mapped_column(Integer)
    display_value: Mapped[str] = mapped_column(String(60))  # what the contributor gets, e.g. "5 000 GNF"
    stock: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False, index=True)
    sort_order: Mapped[int] = mapped_column(Integer, default=0)

    @property
    def in_stock(self) -> bool:
        """False once the stock is used up (an unlimited offer is always in stock)."""
        return self.stock is None or self.stock > 0


class Redemption(TimestampMixin, Base):
    """A contributor's request to exchange points for an offer.

    The points are debited when the request is made (a negative `PointEntry`) and given back if an administrator
    refuses it. `id` is created by the phone: sending the same request again changes nothing (idempotence). The
    title and value of the offer are copied so that the history does not change when the offer is edited.
    """

    __tablename__ = "redemptions"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    contributor_id: Mapped[str] = mapped_column(ForeignKey("contributors.id", ondelete="CASCADE"), index=True)
    account_id: Mapped[str | None] = mapped_column(ForeignKey("accounts.id", ondelete="SET NULL"), index=True)
    offer_id: Mapped[str] = mapped_column(ForeignKey("reward_offers.id", ondelete="RESTRICT"), index=True)
    offer_title: Mapped[str] = mapped_column(String(120))
    display_value: Mapped[str] = mapped_column(String(60))
    points: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default=RedemptionStatus.PENDING, index=True)
    decision_note: Mapped[str | None] = mapped_column(String(500))
    decided_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    decided_by_name: Mapped[str | None] = mapped_column(String(150))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    account = relationship("Account", lazy="joined")

    @property
    def phone_masked(self) -> str | None:
        """Phone number of the account, masked (+224*******12), or None."""
        return mask_phone(self.account.phone) if self.account and self.account.phone else None
