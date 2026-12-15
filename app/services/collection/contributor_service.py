"""Ce fichier sert à inscrire les contributeurs (sans compte), gérer leur profil et leur droit de retrait."""

import hashlib
import hmac
import secrets
from datetime import UTC, datetime

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import RecordingStatus, SyncResult
from app.core.exceptions import AuthenticationError, ConflictError, ValidationError
from app.core.storage import delete_recording_file, save_recording
from app.database.base import as_utc, utcnow
from app.database.models.collection.contributor import Contributor
from app.database.repositories.collection.contributor_repository import ContributorRepository
from app.database.repositories.collection.recording_repository import RecordingRepository, ValidationRepository
from app.database.repositories.collection.reward_repository import RewardRepository
from app.schemas.collection.contributor import ContributorRegister, ContributorUpdate
from app.services.collection.language_service import LanguageService


CONSENT_EPOCH = datetime(2026, 12, 1, tzinfo=UTC)  # aucune version de l'application n'existait avant


def hash_device_token(token: str) -> str:
    """Empreinte SHA-256 d'un jeton d'appareil (le jeton lui-même n'est jamais stocké).

    Args:
        token: jeton envoyé par le téléphone.

    Returns:
        L'empreinte hexadécimale.
    """
    return hashlib.sha256(token.encode()).hexdigest()


class ContributorService:
    """Règles des contributeurs."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service avec la session de la requête."""
        self.session = session
        self.contributors = ContributorRepository(session)

    async def register(self, payload: ContributorRegister) -> tuple[Contributor, SyncResult]:
        """Enregistre l'identité créée hors connexion par le téléphone (SIM-04, API-07). Idempotent.

        Sans consentement explicite, rien n'est créé. La date du consentement est celle du téléphone (bornée :
        jamais dans le futur, jamais avant la sortie de l'application).

        Raises:
            ConflictError: identifiant déjà pris avec un autre secret.
            ValidationError: consentement absent.
        """
        contributor_id = payload.id.lower()
        token_hash = hash_device_token(payload.device_secret)
        existing = await self.contributors.get(contributor_id)
        if existing is not None:
            if not hmac.compare_digest(existing.token_hash or "", token_hash):
                raise ConflictError("Cet identifiant est déjà utilisé.", details={"id": contributor_id})
            return existing, SyncResult.ALREADY_RECEIVED
        if not payload.consent.accepted:
            raise ValidationError(
                "Le consentement est nécessaire pour participer.", details={"field": "consent.accepted"}
            )
        await LanguageService(self.session).get_active(payload.language_code)
        if await self.contributors.get_by_token_hash(token_hash) is not None:
            raise ConflictError("Ce secret d'appareil est déjà utilisé.")
        now = utcnow()
        given_at = as_utc(payload.consent.given_at) or now
        if not CONSENT_EPOCH <= given_at <= now:
            given_at = now  # horloge du téléphone déréglée
        data = payload.model_dump(exclude={"id", "device_secret", "consent"})
        contributor = await self.contributors.create(
            **data,
            id=contributor_id,
            token_hash=token_hash,
            consent_method=payload.consent.method,
            consent_version=payload.consent.version,
            consent_given_at=given_at,
            last_seen_at=now,
        )
        return contributor, SyncResult.ACCEPTED

    async def resolve(self, token: str | None) -> Contributor:
        """Retrouve le contributeur d'un jeton d'appareil."""
        if not token:
            raise AuthenticationError("Jeton d'appareil manquant (en-tête X-Device-Token).")
        contributor = await self.contributors.get_by_token_hash(hash_device_token(token))
        if contributor is not None and contributor.merged_into_id:
            # Téléphone rattaché à un compte Challenger (API-10) : il agit au nom du compte
            contributor = await self.contributors.get(contributor.merged_into_id)
        if contributor is None or not contributor.is_active:
            raise AuthenticationError("Jeton d'appareil inconnu ou révoqué.")
        return contributor

    async def update(self, contributor: Contributor, payload: ContributorUpdate) -> Contributor:
        """Modifie le profil (les voix déjà envoyées gardent le profil du moment)."""
        changes = payload.model_dump(exclude_unset=True)
        if "language_code" in changes:
            await LanguageService(self.session).get_active(changes["language_code"])
        return await self.contributors.update(contributor, **changes, last_seen_at=utcnow())

    async def save_consent_audio(self, contributor: Contributor, upload: UploadFile) -> Contributor:
        """Conserve le « oui » dit à voix haute, preuve du consentement vocal."""
        previous = contributor.consent_audio_path
        stored = await save_recording(upload, "consentements", contributor.id, utcnow().strftime("%Y/%m"))
        if previous and previous != stored.relative_path:
            delete_recording_file(previous)
        return await self.contributors.update(contributor, consent_audio_path=stored.relative_path)

    async def withdraw(self, contributor: Contributor) -> int:
        """Retrait du consentement : voix supprimées du disque, jeton révoqué, profil effacé.

        Returns:
            Le nombre d'enregistrements retirés.
        """
        recording_ids = await RecordingRepository(self.session).ids_of(contributor.id)
        paths = await RecordingRepository(self.session).withdraw_all(contributor.id)
        await RewardRepository(self.session).cancel_for(
            contributor_id=contributor.id, recording_ids=recording_ids, now=utcnow()
        )
        for path in [*paths, contributor.consent_audio_path]:
            delete_recording_file(path)
        await self.contributors.update(
            contributor,
            is_active=False,
            withdrawn_at=utcnow(),
            token_hash=hash_device_token(secrets.token_urlsafe(32)),  # l'ancien jeton ne marche plus
            age_range=None,
            gender=None,
            region=None,
            dialect=None,
            phone=None,
            email=None,
            consent_audio_path=None,
        )
        return len(paths)

    async def stats(self, contributor: Contributor) -> dict:
        """Compteurs du contributeur, annoncés à voix haute par l'application."""
        by_status = await RecordingRepository(self.session).stats_for_contributor(contributor.id)
        total = sum(n for status, (n, _) in by_status.items() if status != RecordingStatus.WITHDRAWN)
        ms = sum(d for status, (_, d) in by_status.items() if status != RecordingStatus.WITHDRAWN)
        return {
            "recordings": total,
            "recordings_validated": by_status.get(RecordingStatus.VALIDATED, (0, 0))[0],
            "recordings_pending": by_status.get(RecordingStatus.PENDING, (0, 0))[0],
            "minutes_recorded": round(ms / 60000, 1),
            "validations_given": await ValidationRepository(self.session).count_by_contributor(contributor.id),
        }

    async def touch(self, contributor: Contributor) -> None:
        """Note la dernière activité (au plus une écriture par heure)."""
        last = as_utc(contributor.last_seen_at)
        now = utcnow()
        if last is None or (now - last).total_seconds() > 3600:
            contributor.last_seen_at = now
