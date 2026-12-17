"""Collaborator campaigns: a lab, an NGO or an operator funds the collection of hours in one language and theme."""

from datetime import date

from sqlalchemy import BigInteger, Date, ForeignKey, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.constants import CampaignStatus
from app.database.base import Base, TimestampMixin, new_id


class Campaign(TimestampMixin, Base):
    """A paid collection, for example "50 hours of Soussou on health".

    The budget funds the rewards of the contributors; it is a figure shown to people, no payment goes through the
    platform. Missions can be linked to a campaign (`Prompt.campaign_id`): its progress then counts the voices of
    those missions only, otherwise the voices of its language and theme.
    """

    __tablename__ = "campaigns"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    organization: Mapped[str] = mapped_column(String(150))
    title: Mapped[str] = mapped_column(String(150))
    language_code: Mapped[str] = mapped_column(ForeignKey("languages.code"), index=True)
    theme: Mapped[str] = mapped_column(String(32))
    target_hours: Mapped[int] = mapped_column(Integer)  # goal in validated hours
    budget_gnf: Mapped[int] = mapped_column(BigInteger)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(16), default=CampaignStatus.DRAFT, index=True)
    created_by_id: Mapped[str | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"), index=True)
    created_by_name: Mapped[str | None] = mapped_column(String(150))
