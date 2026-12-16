"""Reward schemas: offers, exchange requests and administrator decisions."""

from datetime import datetime
from typing import ClassVar, Literal
from uuid import UUID

from pydantic import Field

from app.core.constants import MobileOperator, RedemptionStatus, RewardKind, SyncResult
from app.schemas.common.base import InputModel, ORMModel


class RewardOfferCreate(InputModel):
    """New reward offer, inactive by default."""

    title: str = Field(min_length=3, max_length=120, examples=["Crédit Orange 5 000 GNF"])
    kind: RewardKind
    operator: MobileOperator | None = None
    cost_points: int = Field(ge=1, le=1_000_000, description="Points débités pour un échange.")
    display_value: str = Field(min_length=1, max_length=60, description="Ce que reçoit le contributeur.")
    stock: int | None = Field(
        default=None, ge=0, le=1_000_000, description="Échanges encore possibles ; vide : illimité."
    )
    is_active: bool = False
    sort_order: int | None = Field(default=None, ge=0, le=1000, description="Par défaut, après les autres offres.")


class RewardOfferUpdate(InputModel):
    """Partial change of an offer; `isActive` shows or hides it, `stock: null` makes it unlimited."""

    not_nullable: ClassVar[frozenset[str]] = frozenset(
        {"title", "kind", "cost_points", "display_value", "is_active", "sort_order"}
    )

    title: str | None = Field(default=None, min_length=3, max_length=120)
    kind: RewardKind | None = None
    operator: MobileOperator | None = None
    cost_points: int | None = Field(default=None, ge=1, le=1_000_000)
    display_value: str | None = Field(default=None, min_length=1, max_length=60)
    stock: int | None = Field(default=None, ge=0, le=1_000_000)
    is_active: bool | None = None
    sort_order: int | None = Field(default=None, ge=0, le=1000)


class RewardOfferOut(ORMModel):
    """Offer as shown to contributors."""

    id: str
    title: str
    kind: RewardKind
    operator: MobileOperator | None
    cost_points: int
    display_value: str
    in_stock: bool = Field(description="Faux quand le stock est épuisé.")


class RewardOfferAdminOut(ORMModel):
    """Offer as managed in the back office."""

    id: str
    title: str
    kind: RewardKind
    operator: MobileOperator | None
    cost_points: int
    display_value: str
    stock: int | None = Field(description="Échanges encore possibles ; null : illimité.")
    is_active: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


class RedemptionIn(InputModel):
    """Exchange request sent by the phone."""

    id: UUID = Field(description="UUID créé par le téléphone (clé d'idempotence) : un renvoi ne débite pas deux fois.")
    offer_id: str = Field(min_length=1, max_length=36)


class RedemptionOut(ORMModel):
    """An exchange request, as the contributor sees it."""

    id: str
    offer_id: str
    offer_title: str
    display_value: str
    points: int = Field(description="Points débités.")
    status: RedemptionStatus
    created_at: datetime
    decided_at: datetime | None


class RedemptionReceipt(ORMModel):
    """Answer to an exchange request, with the points left."""

    result: SyncResult = Field(description="accepte : demande créée ; deja_recu : renvoi, rien n'est débité.")
    redemption: RedemptionOut
    confirmed_points: int = Field(description="Points confirmés restants, après l'échange.")


class RedemptionAdminOut(RedemptionOut):
    """An exchange request, as the back office sees it."""

    contributor_id: str
    phone_masked: str | None = Field(description="Numéro du compte, masqué.")
    decision_note: str | None
    decided_by_name: str | None


class RedemptionDecisionIn(InputModel):
    """Serve a pending request, or refuse it (the points are given back)."""

    status: Literal[RedemptionStatus.SERVED, RedemptionStatus.REFUSED]
    note: str | None = Field(default=None, max_length=500)
