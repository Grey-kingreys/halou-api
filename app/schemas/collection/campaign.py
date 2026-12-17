"""Campaign schemas: what a collaborator writes, the progress they follow, and the voice samples they listen to."""

import datetime
from typing import ClassVar, Literal

from pydantic import Field, model_validator

from app.core.constants import CampaignStatus
from app.schemas.collection.prompt import ThemeCode
from app.schemas.common.base import InputModel, ORMModel


MAX_TARGET_HOURS = 100_000
MAX_BUDGET_GNF = 1_000_000_000_000


class CampaignCreate(InputModel):
    """New campaign, kept as a draft unless `submit` sends it at once to the administrators."""

    organization: str = Field(min_length=2, max_length=150, examples=["Institut Pasteur de Guinée"])
    title: str = Field(min_length=3, max_length=150, examples=["50 heures de soussou sur la santé"])
    language_code: str = Field(min_length=2, max_length=8, examples=["sus"])
    theme: ThemeCode
    target_hours: int = Field(ge=1, le=MAX_TARGET_HOURS, description="Objectif en heures de voix validées.")
    budget_gnf: int = Field(ge=0, le=MAX_BUDGET_GNF, description="Budget en francs guinéens (affiché, non prélevé).")
    starts_on: datetime.date
    ends_on: datetime.date
    submit: bool = Field(default=False, description="Vrai : envoyée tout de suite aux administrateurs.")

    @model_validator(mode="after")
    def _dates_in_order(self) -> "CampaignCreate":
        if self.ends_on < self.starts_on:
            raise ValueError("La date de fin doit venir après la date de début.")
        return self


class CampaignUpdate(InputModel):
    """Partial change of a draft campaign."""

    not_nullable: ClassVar[frozenset[str]] = frozenset(
        {"organization", "title", "language_code", "theme", "target_hours", "budget_gnf", "starts_on", "ends_on"}
    )

    organization: str | None = Field(default=None, min_length=2, max_length=150)
    title: str | None = Field(default=None, min_length=3, max_length=150)
    language_code: str | None = Field(default=None, min_length=2, max_length=8)
    theme: ThemeCode | None = None
    target_hours: int | None = Field(default=None, ge=1, le=MAX_TARGET_HOURS)
    budget_gnf: int | None = Field(default=None, ge=0, le=MAX_BUDGET_GNF)
    starts_on: datetime.date | None = None
    ends_on: datetime.date | None = None


class CampaignStatusIn(InputModel):
    """Status change made by an administrator: activate a submitted campaign, or finish it."""

    status: Literal[CampaignStatus.ACTIVE, CampaignStatus.FINISHED]


class CampaignDay(ORMModel):
    """Hours of one day for a campaign, by creation date of the voices."""

    date: datetime.date
    hours_recorded: float
    hours_validated: float


class CampaignOut(ORMModel):
    """A campaign with its computed progress."""

    id: str
    organization: str
    title: str
    language_code: str
    theme: str
    target_hours: int
    budget_gnf: int
    starts_on: datetime.date
    ends_on: datetime.date
    status: CampaignStatus
    created_by_name: str | None
    created_at: datetime.datetime
    updated_at: datetime.datetime
    missions_count: int = Field(description="Missions liées ; 0 : la progression compte la langue et le thème.")
    hours_recorded: float = Field(description="Heures collectées qui comptent pour la campagne.")
    hours_validated: float = Field(description="Heures validées qui comptent pour la campagne.")
    progress_percent: int = Field(description="Heures validées sur l'objectif, en pourcentage (peut dépasser 100).")
    budget_committed_gnf: int = Field(description="Budget engagé estimé : part du budget égale à la progression.")
    daily: list[CampaignDay] = Field(description="Heures par jour sur les 30 derniers jours de la campagne.")


class SampleOut(ORMModel):
    """A validated voice offered for listening: no speaker data, only what was asked."""

    id: str
    language_code: str
    theme: str | None
    duration_ms: int
    prompt_text_fr: str | None = Field(description="Ce qui était demandé, en français.")
