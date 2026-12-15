"""Ce fichier sert à définir les schémas des enregistrements, des écoutes et de la synchronisation."""

from datetime import datetime

from pydantic import Field

from app.core.constants import RecordingStatus, RejectionReason, SyncResult, Vote
from app.schemas.common.base import InputModel, ORMModel


class RecordingReceipt(ORMModel):
    """Accusé de réception d'un enregistrement : le téléphone peut supprimer sa copie locale."""

    id: str
    result: SyncResult
    status: RecordingStatus
    received_at: datetime


class ValidationTaskOut(ORMModel):
    """Enregistrement à écouter puis juger (oui / non)."""

    id: str
    language_code: str
    duration_ms: int
    audio_url: str = Field(description="À télécharger avec l'en-tête X-Device-Token.")
    prompt_id: str | None
    image_url: str | None = Field(description="Image de la mission, pour juger une description.")
    prompt_audio_url: str | None = Field(description="Consigne de la mission dans la langue.")


class ValidationIn(InputModel):
    """Avis d'un auditeur, créé hors connexion avec son propre identifiant."""

    id: str = Field(pattern=r"^[0-9a-fA-F-]{36}$", description="UUID créé par le téléphone.")
    recording_id: str = Field(max_length=36)
    vote: Vote
    reason: RejectionReason | None = Field(default=None, description="Raison d'un « non » (facultative).")


class ValidationBatch(InputModel):
    """Lot d'avis envoyé quand le réseau revient."""

    items: list[ValidationIn] = Field(min_length=1, max_length=100)


class SyncItemResult(ORMModel):
    """Résultat d'un élément du lot."""

    id: str
    result: SyncResult
    code: str | None = Field(default=None, description="Raison d'un refus (code stable).")


class SyncBatchResult(ORMModel):
    """Résultat d'un lot : le téléphone supprime les éléments `accepte` et `deja_recu`, garde les autres."""

    items: list[SyncItemResult]


class SyncStatusIn(InputModel):
    """Question du téléphone : lesquels de ces éléments en attente le serveur a-t-il déjà ?"""

    recording_ids: list[str] = Field(default_factory=list, max_length=500)
    validation_ids: list[str] = Field(default_factory=list, max_length=500)


class SyncStatusOut(ORMModel):
    """Éléments déjà reçus (à retirer de la file du téléphone)."""

    received_recordings: list[str]
    received_validations: list[str]


class RecordingAdminOut(ORMModel):
    """Enregistrement vu par le back-office."""

    id: str
    contributor_id: str
    prompt_id: str | None
    language_code: str
    status: RecordingStatus
    mime_type: str
    size_bytes: int
    duration_ms: int
    recorded_at: datetime
    received_at: datetime
    level_dbfs: float | None
    attempts: int
    speaker_age_range: str | None
    speaker_gender: str | None
    speaker_region: str | None
    speaker_dialect: str | None
    votes_yes: int
    votes_no: int
    transcription: str | None
    reviewed_at: datetime | None
    review_note: str | None


class RecordingReview(InputModel):
    """Contrôle par un linguiste : statut final et/ou transcription."""

    status: RecordingStatus | None = Field(default=None, description="valide ou rejete (prioritaire sur les votes).")
    transcription: str | None = Field(default=None, max_length=5000)
    review_note: str | None = Field(default=None, max_length=500)
