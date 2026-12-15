"""Ce fichier sert à définir les schémas des missions (back-office) et des lots de missions (application)."""

from datetime import datetime
from typing import Literal

from pydantic import Field

from app.core.constants import ContentStatus, PromptKind
from app.schemas.common.base import InputModel, ORMModel


ThemeCode = Literal[
    "sante",
    "marche",
    "transport",
    "agriculture",
    "salutations",
    "famille",
    "commerce",
    "nombres",
    "vie_quotidienne",
    "education",
    "meteo",
    "contes",
]


class MissionOut(ORMModel):
    """Mission envoyée au téléphone, dans sa langue : une image, une consigne audio, rien à lire."""

    id: str
    language_code: str
    kind: PromptKind
    theme: str
    image_url: str | None
    audio_url: str = Field(description="Consigne dite dans la langue.")
    expires_at: datetime | None = Field(default=None, description="Fin de la réservation (48 h).")


class MissionBatchIn(InputModel):
    """Demande d'un lot de missions (API-03)."""

    language_code: str | None = Field(default=None, max_length=8, description="Par défaut, la langue du profil.")
    size: int | None = Field(default=None, ge=1, le=20, description="10 par défaut.")


class MissionBatchOut(ORMModel):
    """Lot réservé : à garder sur le téléphone (images et audios en cache) pour travailler hors connexion."""

    missions: list[MissionOut]
    reserved_until: datetime | None = Field(description="La réservation la plus courte du lot.")


class PromptAudioOut(ORMModel):
    """Consigne d'une mission dans une langue, et ses voix reçues."""

    language_code: str
    audio_url: str
    text_native: str | None
    recordings_count: int


class PromptOut(ORMModel):
    """Mission vue par le back-office."""

    id: str
    kind: PromptKind
    theme: str
    image_url: str | None
    text_fr: str | None
    quota: int = Field(description="Voix visées par langue.")
    status: ContentStatus
    audios: list[PromptAudioOut]
    created_at: datetime
    updated_at: datetime


class PromptCreate(InputModel):
    """Création d'une mission ; l'image et les consignes audio par langue se téléversent ensuite."""

    kind: PromptKind
    theme: ThemeCode
    text_fr: str | None = Field(default=None, max_length=2000, examples=["Dites ce que vous voyez sur cette image."])
    quota: int | None = Field(default=None, ge=1, le=100_000, description="5 par défaut (démo).")


class PromptUpdate(InputModel):
    """Modification partielle d'une mission."""

    not_nullable = frozenset({"kind", "theme", "quota"})

    kind: PromptKind | None = None
    theme: ThemeCode | None = None
    text_fr: str | None = Field(default=None, max_length=2000)
    quota: int | None = Field(default=None, ge=1, le=100_000)


class StatusChange(InputModel):
    """Changement de statut de publication."""

    status: ContentStatus
