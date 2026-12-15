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
    by_gender: dict[str, int] = Field(description="Enregistrements par genre du locuteur (« inconnu » si non dit).")
    by_age_range: dict[str, int]
    by_region: dict[str, int]
