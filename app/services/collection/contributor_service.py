"""Ce fichier sert à inscrire les contributeurs (sans compte), gérer leur profil et leur droit de retrait."""

import hashlib
import secrets

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.constants import RecordingStatus
from app.core.exceptions import AuthenticationError, ValidationError
from app.core.storage import delete_recording_file, save_recording
from app.database.base import as_utc, utcnow
from app.database.models.collection.contributor import Contributor
from app.database.repositories.collection.contributor_repository import ContributorRepository
from app.database.repositories.collection.recording_repository import RecordingRepository, ValidationRepository
from app.schemas.collection.contributor import ContributorRegister, ContributorUpdate
from app.services.collection.challenger_service import ChallengerService
from app.services.collection.language_service import LanguageService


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

    async def register(self, payload: ContributorRegister) -> tuple[Contributor, str]:
        """Inscrit un téléphone. Sans consentement explicite, rien n'est créé."""
        if not payload.consent.accepted:
            raise ValidationError(
                "Le consentement est nécessaire pour participer.", details={"field": "consent.accepted"}
            )
        await LanguageService(self.session).get_active(payload.language_code)
        token = secrets.token_urlsafe(32)
        now = utcnow()
        data = payload.model_dump(exclude={"consent"})
        contributor = await self.contributors.create(
            **data,
            token_hash=hash_device_token(token),
            consent_method=payload.consent.method,
            consent_version=payload.consent.version,
            consent_given_at=now,
            last_seen_at=now,
        )
        return contributor, token

    async def resolve(self, token: str | None) -> Contributor:
        """Retrouve le contributeur d'un jeton d'appareil."""
        if not token:
            raise AuthenticationError("Jeton d'appareil manquant (en-tête X-Device-Token).")
        contributor = await self.contributors.get_by_token_hash(hash_device_token(token))
        if contributor is None:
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
        paths = await RecordingRepository(self.session).withdraw_all(contributor.id)
        for path in [*paths, contributor.consent_audio_path]:
            delete_recording_file(path)
        await ChallengerService(self.session).detach_on_withdrawal(contributor)  # le numéro ou l'email est effacé aussi
        await self.contributors.update(
            contributor,
            is_active=False,
            withdrawn_at=utcnow(),
            token_hash=hash_device_token(secrets.token_urlsafe(32)),  # l'ancien jeton ne marche plus
            age_range=None,
            gender=None,
            region=None,
            dialect=None,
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
