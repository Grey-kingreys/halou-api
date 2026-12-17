"""Ce fichier sert à définir les schémas des consignes."""

from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from app.core.constants import ContentStatus, PromptKind
from app.schemas.common.base import InputModel, ORMModel


ThemeCode = Literal[
    "salutations",
    "famille",
    "sante",
    "agriculture",
    "commerce",
    "nombres",
    "vie_quotidienne",
    "education",
    "meteo",
    "contes",
]


class PromptBase(ORMModel):
    """Champs d'une consigne communs au téléphone et au back-office."""

    id: str
    language_code: str
    kind: PromptKind
    theme: str
    audio_url: str | None = Field(
        description="Consigne dite à voix haute, jouée seule. Null : jouer seul le guide `consigne_mission` de la langue."
    )
    image_url: str | None = None
    word_fr: str | None = Field(default=None, description="Mot français caché derrière l'image (consignes image).")
    sentence_fr: str | None = Field(default=None, description="Phrase française qui décrit l'image.")
    text_native: str | None = Field(description="Texte dans la langue : ce qu'il faut dire quand il n'y a pas d'audio.")
    text_fr: str | None = Field(description="Même texte en français.")


class TaskOut(PromptBase):
    """Consigne envoyée au téléphone : une action, une voix, éventuellement une image.

    Pour une image, `textNative` et `textFr` sont toujours `null` : ils diraient la réponse attendue.
    """

    @model_validator(mode="after")
    def _hide_image_texts(self) -> "TaskOut":
        """Retire les textes d'une consigne image."""
        if self.kind == PromptKind.DESCRIBE_IMAGE:
            self.text_native = None
            self.text_fr = None
        return self


class PromptOut(PromptBase):
    """Consigne vue par le back-office."""

    target_recordings: int = Field(description="Objectif : nombre de voix validées visées pour cette consigne.")
    recordings_count: int = Field(description="Voix reçues (validées, en attente ou rejetées).")
    validated_count: int = Field(
        description="Voix validées (statut valide) : c'est ce nombre qui est comparé à l'objectif."
    )
    status: ContentStatus
    created_at: datetime
    updated_at: datetime


class PromptCreate(InputModel):
    """Création d'une consigne (l'audio et l'image se téléversent ensuite)."""

    language_code: str = Field(max_length=8)
    kind: PromptKind
    theme: ThemeCode
    text_native: str | None = Field(default=None, max_length=2000)
    text_fr: str | None = Field(default=None, max_length=2000)
    word_fr: str | None = Field(
        default=None, max_length=80, description="Mot français (obligatoire pour publier une image)."
    )
    sentence_fr: str | None = Field(default=None, max_length=2000, description="Phrase française (idem).")
    target_recordings: int = Field(default=50, ge=1, le=100_000)


class PromptUpdate(InputModel):
    """Modification partielle d'une consigne."""

    not_nullable = frozenset({"kind", "theme", "target_recordings"})

    kind: PromptKind | None = None
    theme: ThemeCode | None = None
    text_native: str | None = Field(default=None, max_length=2000)
    text_fr: str | None = Field(default=None, max_length=2000)
    word_fr: str | None = Field(default=None, max_length=80)
    sentence_fr: str | None = Field(default=None, max_length=2000)
    target_recordings: int | None = Field(default=None, ge=1, le=100_000)


class StatusChange(InputModel):
    """Changement de statut de publication."""

    status: ContentStatus
