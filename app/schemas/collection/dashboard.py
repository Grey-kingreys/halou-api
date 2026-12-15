"""Ce fichier sert à définir les schémas du tableau de bord de la collecte."""

from pydantic import Field

from app.schemas.common.base import ORMModel


class LanguageStats(ORMModel):
    """Avancement d'une langue."""

    code: str
    name: str
    contributors: int
    recordings: int
    recordings_validated: int
    hours_recorded: float
    hours_validated: float
    prompts_published: int


class Breakdown(ORMModel):
    """Volumes d'un groupe de voix."""

    recordings: int
    hours_recorded: float
    hours_validated: float


class DashboardOut(ORMModel):
    """Vue d'ensemble : volumes et équilibre des voix (âge, genre, région)."""

    contributors: int
    recordings: int
    recordings_pending: int
    recordings_validated: int
    recordings_rejected: int
    hours_recorded: float
    hours_validated: float
    validations: int
    languages: list[LanguageStats]
    by_gender: dict[str, Breakdown] = Field(description="Par genre du locuteur (« inconnu » s'il ne l'a pas dit).")
    by_age_range: dict[str, Breakdown]
    by_region: dict[str, Breakdown]
    by_mode: dict[str, Breakdown] = Field(description="Par parcours : simple (sans compte) ou challenger.")
