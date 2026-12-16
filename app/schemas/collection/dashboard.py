"""Ce fichier sert à définir les schémas du tableau de bord de la collecte."""

import datetime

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


class BreakdownRow(ORMModel):
    """Volumes d'une valeur (une région, un genre, une tranche d'âge ou un parcours)."""

    key: str = Field(description="Valeur brute (« inconnu » si non dite).")
    recordings: int
    recordings_validated: int
    hours_recorded: float
    hours_validated: float


class Breakdowns(ORMModel):
    """Volumes par région, genre, tranche d'âge et parcours, triés par clé."""

    regions: list[BreakdownRow]
    genders: list[BreakdownRow]
    age_ranges: list[BreakdownRow]
    modes: list[BreakdownRow] = Field(
        description="Parcours du contributeur de la voix : « challenger » si son téléphone est rattaché à un compte "
        "(contributors.account_id), sinon « simple »."
    )


class DailyStats(ORMModel):
    """Volumes d'une journée, selon la date de création des voix."""

    date: datetime.date = Field(description="Jour (AAAA-MM-JJ).")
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
    by_gender: dict[str, int] = Field(description="Enregistrements par genre du locuteur (« inconnu » si non dit).")
    by_age_range: dict[str, int]
    by_region: dict[str, int]
    breakdowns: Breakdowns = Field(description="Enregistrements et heures (collectées, validées) par ligne.")
    daily: list[DailyStats] = Field(
        description="Les 30 derniers jours, du plus ancien à aujourd'hui, jours sans voix compris (à 0)."
    )


class DatasetRowOut(ORMModel):
    """Une voix du jeu de données : les colonnes du CSV d'export (même ordre) et l'adresse d'écoute."""

    id: str
    id_consigne: str | None
    mot_fr: str | None
    phrase_fr: str | None
    langue: str
    fichier: str | None
    duree_ms: int
    format: str
    type_consigne: str | None
    theme: str | None
    texte_langue: str | None
    texte_fr: str | None
    transcription: str | None
    age: str | None
    genre: str | None
    region: str | None
    variante: str | None
    votes_oui: int
    votes_non: int
    enregistre_le: datetime.datetime
    sha256: str
    audio_url: str | None = Field(
        description="Adresse de l'écoute (GET, jeton du back-office requis, droit « Écouter les enregistrements »)."
    )
