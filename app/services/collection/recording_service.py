"""Ce fichier sert à recevoir les voix envoyées hors connexion, organiser les écoutes et le contrôle linguistique.

Synchronisation : le téléphone crée lui-même l'identifiant (UUID) de chaque enregistrement et de chaque avis.
Renvoyer un élément déjà reçu ne crée jamais de doublon : la réponse dit « deja_recu » et le téléphone peut
effacer sa copie. Un réseau qui coupe au milieu d'un envoi n'a donc aucune conséquence.
"""

import uuid
from collections.abc import Sequence
from datetime import datetime

from fastapi import UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import AuthenticatedUser
from app.core.config import settings
from app.core.constants import AuditAction, RecordingStatus, SyncResult, Vote
from app.core.exceptions import (
    AccountRequiredError,
    ConflictError,
    MissionAlreadyDoneError,
    NotFoundError,
    PermissionDeniedError,
    ValidationError,
)
from app.core.storage import delete_recording_file, recording_file, save_recording
from app.database.base import as_utc, utcnow
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.recording import Recording
from app.database.repositories.collection.prompt_repository import PromptRepository
from app.database.repositories.collection.recording_repository import RecordingRepository, ValidationRepository
from app.observability.metrics import RECORDINGS_TOTAL, VALIDATIONS_TOTAL
from app.schemas.collection.recording import RecordingReview, ValidationIn
from app.services.collection.language_service import LanguageService
from app.services.collection.points_service import PointsService
from app.services.common.audit_service import AuditService


MODULE = "Enregistrements"


def _check_uuid(value: str, field: str) -> str:
    try:
        return str(uuid.UUID(value))
    except ValueError as exc:
        raise ValidationError("Identifiant invalide : UUID attendu.", details={"field": field}) from exc


class RecordingService:
    """Règles des enregistrements et des écoutes."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service avec la session de la requête."""
        self.session = session
        self.recordings = RecordingRepository(session)
        self.validations = ValidationRepository(session)

    # ------------------------------------------------------------------ réception
    async def receive(
        self,
        contributor: Contributor,
        *,
        recording_id: str,
        prompt_id: str,
        duration_ms: int,
        recorded_at: datetime,
        checksum_sha256: str | None,
        upload: UploadFile,
    ) -> tuple[Recording, SyncResult]:
        """Reçoit une voix. Idempotent : un renvoi du même identifiant renvoie l'accusé déjà donné.

        Returns:
            (enregistrement, accepte | deja_recu).

        Raises:
            ConflictError: identifiant déjà utilisé par un autre téléphone.
            ValidationError: fichier, durée, consigne (obligatoire) ou empreinte invalides.
        """
        recording_id = _check_uuid(recording_id, "id")
        existing = await self.recordings.get(recording_id)
        if existing is not None:
            if existing.contributor_id != contributor.id:
                raise ConflictError("Cet identifiant d'enregistrement est déjà utilisé.", details={"id": recording_id})
            RECORDINGS_TOTAL.labels(existing.language_code, SyncResult.ALREADY_RECEIVED).inc()
            return existing, SyncResult.ALREADY_RECEIVED

        if await self.recordings.prompt_done_by_person(contributor, _check_uuid(prompt_id, "promptId")):
            raise MissionAlreadyDoneError(details={"field": "promptId"})

        # Every voice belongs to a prompt: the French word and sentence come from it by join (dataset labels).
        prompt = await PromptRepository(self.session).get(_check_uuid(prompt_id, "promptId"))
        if prompt is None:
            raise ValidationError("Consigne inconnue.", details={"field": "promptId"})
        language_code = prompt.language_code
        await LanguageService(self.session).get_active(language_code)
        if not settings.AUDIO_MIN_DURATION_MS <= duration_ms <= settings.AUDIO_MAX_DURATION_MS:
            raise ValidationError(
                f"Durée hors limites ({settings.AUDIO_MIN_DURATION_MS / 1000:g} s à "
                f"{settings.AUDIO_MAX_DURATION_MS / 1000:g} s).",
                details={"field": "durationMs"},
            )
        recorded_at = as_utc(recorded_at) or utcnow()
        now = utcnow()
        if recorded_at > now.replace(year=now.year + 1):
            recorded_at = now  # horloge du téléphone déréglée : on garde l'heure de réception

        stored = await save_recording(upload, language_code, recording_id, now.strftime("%Y/%m"))
        if checksum_sha256 and checksum_sha256.lower() != stored.sha256:
            delete_recording_file(stored.relative_path)
            raise ValidationError(
                "Le fichier a été abîmé pendant l'envoi : renvoyez-le.", details={"field": "checksumSha256"}
            )
        try:
            async with self.session.begin_nested():
                recording = await self.recordings.create(
                    id=recording_id,
                    contributor_id=contributor.id,
                    prompt_id=prompt.id,
                    language_code=language_code,
                    audio_path=stored.relative_path,
                    mime_type=stored.mime_type,
                    size_bytes=stored.size_bytes,
                    duration_ms=duration_ms,
                    checksum_sha256=stored.sha256,
                    recorded_at=recorded_at,
                    received_at=now,
                    speaker_age_range=contributor.age_range,
                    speaker_gender=contributor.gender,
                    speaker_region=contributor.region,
                    speaker_dialect=contributor.dialect,
                )
        except IntegrityError:  # deux envois simultanés du même enregistrement
            existing = await self.recordings.get(recording_id)
            if existing is None or existing.contributor_id != contributor.id:
                raise
            return existing, SyncResult.ALREADY_RECEIVED
        prompt.recordings_count += 1
        contributor.last_seen_at = now
        RECORDINGS_TOTAL.labels(language_code, SyncResult.ACCEPTED).inc()
        return recording, SyncResult.ACCEPTED

    async def sync_status(self, contributor: Contributor, recording_ids: list[str], validation_ids: list[str]) -> dict:
        """Indique quels éléments en attente sur le téléphone sont déjà arrivés."""
        return {
            "received_recordings": await self.recordings.existing_ids(recording_ids, contributor.id),
            "received_validations": await self.validations.existing_ids(validation_ids, contributor.id),
        }

    # ------------------------------------------------------------------ écoutes
    async def validation_tasks(
        self, contributor: Contributor, language_code: str | None, limit: int
    ) -> Sequence[Recording]:
        """Voix d'autres personnes à écouter, toujours dans la langue du contributeur.

        Raises:
            ValidationError: une autre langue que celle du contributeur est demandée.
        """
        if language_code and language_code != contributor.language_code:
            raise ValidationError("On n'écoute que des voix de sa propre langue.", details={"field": "languageCode"})
        return await self.recordings.validation_tasks(
            language_code=contributor.language_code,
            contributor=contributor,
            limit=min(limit, settings.TASKS_BATCH_MAX),
        )

    async def audio_for_listener(self, contributor: Contributor, recording_id: str) -> tuple[str, str]:
        """Fichier d'une voix, pour son auteur ou pour un auditeur de la même langue."""
        recording = await self.recordings.get_or_404(recording_id)
        if recording.contributor_id != contributor.id and not contributor.account_id:
            raise AccountRequiredError()  # listening to other people's voices is for Challenger accounts
        allowed = recording.contributor_id == contributor.id or (
            recording.status == RecordingStatus.PENDING and recording.language_code == contributor.language_code
        )
        if not allowed:
            raise PermissionDeniedError("Cet enregistrement n'est pas à écouter.")
        return self._file(recording)

    async def vote_batch(self, contributor: Contributor, items: list[ValidationIn]) -> list[dict]:
        """Enregistre un lot d'avis ; chaque élément a son propre résultat, le lot n'échoue jamais en bloc."""
        results: list[dict] = [{}] * len(items)
        # Each vote locks its voice: process in voice order (stable, so same-voice items keep their received order)
        # so two batches never wait on each other; results are returned in the received order.
        for index in sorted(range(len(items)), key=lambda i: items[i].recording_id):
            item = items[index]
            result, code = await self._vote(contributor, item)
            VALIDATIONS_TOTAL.labels(item.vote, result).inc()
            results[index] = {"id": item.id, "result": result, "code": code}
        contributor.last_seen_at = utcnow()
        return results

    async def _vote(self, contributor: Contributor, item: ValidationIn) -> tuple[SyncResult, str | None]:  # noqa: PLR0911
        validation_id = item.id.lower()
        if await self.validations.get(validation_id) is not None:
            return SyncResult.ALREADY_RECEIVED, None
        recording = await self.recordings.get_for_update(item.recording_id)
        if recording is None:
            return SyncResult.REFUSED, "enregistrement_introuvable"
        if recording.contributor_id == contributor.id or await self._recorded_by_person(contributor, recording):
            return SyncResult.REFUSED, "propre_enregistrement"
        if recording.language_code != contributor.language_code:
            return SyncResult.REFUSED, "autre_langue"
        if await self.validations.get_by_listener(recording.id, contributor.id) is not None:
            return SyncResult.ALREADY_RECEIVED, "deja_ecoute"
        if await self.validations.judged_by_person(contributor, recording.id):
            return SyncResult.REFUSED, "deja_juge"  # another phone of the same account already judged this voice
        if recording.status == RecordingStatus.WITHDRAWN:
            return SyncResult.REFUSED, "enregistrement_retire"
        try:
            async with self.session.begin_nested():
                await self.validations.create(
                    id=validation_id,
                    recording_id=recording.id,
                    contributor_id=contributor.id,
                    vote=item.vote,
                    reason=item.reason if item.vote == Vote.NO else None,
                )
        except IntegrityError:
            return SyncResult.ALREADY_RECEIVED, None
        if item.vote == Vote.YES:
            recording.votes_yes += 1
        else:
            recording.votes_no += 1
        was_validated = recording.status == RecordingStatus.VALIDATED
        self._apply_consensus(recording)
        await self.session.flush()
        if recording.status == RecordingStatus.VALIDATED and not was_validated:
            await PointsService(self.session).award_for_validated(recording)
        return SyncResult.ACCEPTED, None

    async def _recorded_by_person(self, contributor: Contributor, recording: Recording) -> bool:
        """True when the voice was recorded by another phone of the same Challenger account."""
        if not contributor.account_id:
            return False
        author = await self.session.get(Contributor, recording.contributor_id)
        return author is not None and author.account_id == contributor.account_id

    @staticmethod
    def _apply_consensus(recording: Recording) -> None:
        """Valide ou rejette selon les votes, sauf si un linguiste a déjà tranché."""
        if recording.reviewed_at is not None or recording.status != RecordingStatus.PENDING:
            return
        needed = settings.VALIDATION_VOTES_REQUIRED
        if recording.votes_yes >= needed and recording.votes_yes > recording.votes_no:
            recording.status = RecordingStatus.VALIDATED
        elif recording.votes_no >= needed and recording.votes_no > recording.votes_yes:
            recording.status = RecordingStatus.REJECTED

    # ------------------------------------------------------------------ back-office
    async def audio_for_admin(self, recording_id: str) -> tuple[str, str]:
        """Fichier d'une voix pour le back-office."""
        return self._file(await self.recordings.get_or_404(recording_id))

    async def review(self, recording_id: str, payload: RecordingReview, user: AuthenticatedUser) -> Recording:
        """Contrôle d'un linguiste : sa décision l'emporte sur les votes."""
        recording = await self.recordings.get_for_update(recording_id)  # a simultaneous vote must not overwrite this
        if recording is None:
            raise NotFoundError("Enregistrement introuvable.", details={"id": recording_id})
        if recording.status == RecordingStatus.WITHDRAWN:
            raise ConflictError("Enregistrement retiré par son auteur : il ne peut plus être modifié.")
        changes = payload.model_dump(exclude_unset=True)
        if "status" in changes:
            if changes["status"] not in (RecordingStatus.VALIDATED, RecordingStatus.REJECTED, RecordingStatus.PENDING):
                raise ValidationError("Statut possible : valide, rejete ou en_attente.", details={"field": "status"})
            changes["reviewed_at"] = utcnow() if changes["status"] != RecordingStatus.PENDING else None
            changes["reviewed_by_id"] = user.id if changes["status"] != RecordingStatus.PENDING else None
        await self.recordings.update(recording, **changes)
        if recording.status == RecordingStatus.VALIDATED:
            await PointsService(self.session).award_for_validated(recording)
        await AuditService(self.session).log(
            actor=user.full_name,
            actor_id=user.id,
            action=AuditAction.STATUS if "status" in changes else AuditAction.UPDATE,
            module=MODULE,
            resource=recording.id,
            ip_address=user.ip,
            details={k: str(v) for k, v in payload.model_dump(exclude_unset=True).items()},
        )
        return recording

    @staticmethod
    def _file(recording: Recording) -> tuple[str, str]:
        if not recording.audio_path:
            raise NotFoundError("Audio supprimé (consentement retiré).")
        path = recording_file(recording.audio_path)
        if not path.exists():
            raise NotFoundError("Fichier audio introuvable sur le serveur.")
        return str(path), recording.mime_type
