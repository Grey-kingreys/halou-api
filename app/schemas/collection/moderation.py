"""Moderation schemas: flagged voices, suspicious accounts, cross validators."""

from datetime import datetime

from pydantic import Field

from app.core.constants import FlagDecision, FlagReason, FlagStatus, SuspicionReason
from app.schemas.collection.recording import RecordingAdminOut
from app.schemas.common.base import InputModel, ORMModel


class RecordingFlagIn(InputModel):
    """Manual flag on a voice by an administrator."""

    reason: str = Field(min_length=3, max_length=300, description="Motif du signalement.")


class FlagResolutionIn(InputModel):
    """Decision on a flagged voice: keep it, or remove it (audio deleted, never exported)."""

    decision: FlagDecision
    note: str | None = Field(default=None, max_length=500)


class RecordingFlagOut(ORMModel):
    """A flag and, once resolved, the decision made."""

    id: str
    source: FlagReason
    reason: str | None
    status: FlagStatus
    created_by_name: str | None
    created_at: datetime
    decision: FlagDecision | None
    resolution_note: str | None
    resolved_by_name: str | None
    resolved_at: datetime | None


class FlaggedRecordingOut(ORMModel):
    """Flagged voice, with its reasons and the history of its flags."""

    recording: RecordingAdminOut
    status: FlagStatus
    reasons: list[FlagReason] = Field(
        description="avis_partages : en attente, au moins un oui et un non ; signalement : manuel."
    )
    flags: list[RecordingFlagOut]


class SuspiciousContributorOut(ORMModel):
    """Contributor whose activity looks abnormal, with the figures that show it."""

    contributor_id: str
    language_code: str
    reason: SuspicionReason = Field(description="Raison principale (la plus grave).")
    reasons: list[SuspicionReason]
    recordings: int = Field(description="Voix envoyées (hors voix retirées).")
    rejected: int
    rejection_rate: float = Field(description="Part des voix rejetées, de 0 à 1.")
    max_recordings_per_day: int
    same_duration_streak: int = Field(description="Plus longue série de voix de durée quasi identique.")


class ValidatorPairOut(ORMModel):
    """Two contributors who mostly say "yes" to each other's voices."""

    contributor_a: str
    contributor_b: str
    language_code: str
    votes_a_to_b: int = Field(description="« Oui » donnés par A aux voix de B.")
    votes_b_to_a: int
    share_a_to_b: float = Field(description="Part des avis de A donnés aux voix de B, de 0 à 1.")
    share_b_to_a: float
    crossed_votes: int
    rate: float = Field(description="Part des avis de A et B qui sont des « oui » croisés, de 0 à 1.")
