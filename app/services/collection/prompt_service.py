"""Ce fichier sert à gérer les missions (image, consigne audio par langue, quota) et à les distribuer par lots."""

from datetime import timedelta

from fastapi import UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import AuthenticatedUser
from app.core.config import settings
from app.core.constants import CONTENT_TRANSITIONS, AuditAction, ContentStatus, PromptKind
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.storage import save_public_media
from app.database.base import as_utc, utcnow
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.prompt import Prompt, PromptAudio
from app.database.repositories.collection.assignment_repository import AssignmentRepository
from app.database.repositories.collection.language_repository import LanguageRepository
from app.database.repositories.collection.prompt_repository import PromptRepository
from app.schemas.collection.prompt import PromptCreate, PromptUpdate
from app.services.common.audit_service import AuditService


MODULE = "Missions"


class PromptService:
    """Règles des missions et de leur distribution."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service avec la session de la requête."""
        self.session = session
        self.prompts = PromptRepository(session)
        self.assignments = AssignmentRepository(session)
        self.audit = AuditService(session)

    # ------------------------------------------------------------------ distribution (API-01 à API-04)
    async def reserve_batch(self, contributor: Contributor, language_code: str | None, size: int | None) -> list[dict]:
        """Réserve un lot de missions pendant 48 heures et le renvoie, dans la langue du contributeur.

        Les réservations encore en cours sont renvoyées d'abord (un téléphone qui redemande son lot après une
        coupure retrouve le même), puis le lot est complété avec de nouvelles missions.

        Returns:
            Les missions du lot, chacune avec sa consigne audio dans la langue et la fin de sa réservation.
        """
        language_code = language_code or contributor.language_code
        size = size or settings.MISSION_BATCH_SIZE
        now = utcnow()
        held = list(await self.assignments.active_for(contributor.id, language_code, now))
        missing = size - len(held)
        if missing > 0:
            picked = await self.prompts.pick_for(
                language_code=language_code,
                contributor_id=contributor.id,
                gender=contributor.gender,
                region=contributor.region,
                now=now,
                limit=missing,
            )
            expires_at = now + timedelta(hours=settings.MISSION_RESERVATION_HOURS)
            for prompt in picked:
                try:
                    async with self.session.begin_nested():
                        held.append(
                            await self.assignments.create(
                                prompt_id=prompt.id,
                                language_code=language_code,
                                contributor_id=contributor.id,
                                reserved_at=now,
                                expires_at=expires_at,
                            )
                        )
                except IntegrityError:  # même téléphone, deux demandes simultanées : déjà réservée
                    continue
        missions = []
        for assignment in held[:size]:
            prompt = await self.prompts.get(assignment.prompt_id)
            audio = prompt.audio_for(language_code) if prompt else None
            if prompt is None or audio is None:
                continue  # consigne retirée entre-temps
            missions.append(_mission(prompt, audio, as_utc(assignment.expires_at)))
        return missions

    # ------------------------------------------------------------------ back-office (WEB-03)
    async def create(self, payload: PromptCreate, user: AuthenticatedUser) -> Prompt:
        """Crée une mission en brouillon."""
        data = payload.model_dump()
        data["quota"] = data["quota"] or settings.MISSION_DEFAULT_QUOTA
        prompt = await self.prompts.create(**data, created_by_id=user.id, updated_by_id=user.id)
        await self._log(user, AuditAction.CREATE, prompt)
        return await self._reload(prompt.id)

    async def update(self, prompt_id: str, payload: PromptUpdate, user: AuthenticatedUser) -> Prompt:
        """Modifie une mission."""
        prompt = await self.prompts.get_or_404(prompt_id)
        await self.prompts.update(prompt, **payload.model_dump(exclude_unset=True), updated_by_id=user.id)
        await self._log(user, AuditAction.UPDATE, prompt)
        return await self._reload(prompt_id)

    async def put_image(self, prompt_id: str, upload: UploadFile, user: AuthenticatedUser) -> Prompt:
        """Téléverse l'image de la mission (commune aux langues)."""
        prompt = await self.prompts.get_or_404(prompt_id)
        url = await save_public_media(upload, "image", "missions")
        await self.prompts.update(prompt, image_url=url, updated_by_id=user.id)
        await self._log(user, AuditAction.UPDATE, prompt)
        return await self._reload(prompt_id)

    async def put_audio(
        self, prompt_id: str, language_code: str, upload: UploadFile, text_native: str | None, user: AuthenticatedUser
    ) -> Prompt:
        """Téléverse (ou remplace) la consigne audio d'une mission dans une langue."""
        prompt = await self.prompts.get_or_404(prompt_id)
        await LanguageRepository(self.session).get_or_404(language_code)
        url = await save_public_media(upload, "audio", f"missions/{language_code}")
        audio = await self.prompts.get_audio(prompt_id, language_code)
        if audio is None:
            self.session.add(
                PromptAudio(prompt_id=prompt_id, language_code=language_code, audio_url=url, text_native=text_native)
            )
        else:
            audio.audio_url = url
            audio.text_native = text_native
        prompt.updated_by_id = user.id
        await self.session.flush()
        await self._log(user, AuditAction.UPDATE, prompt, {"language": language_code})
        return await self._reload(prompt_id)

    async def delete_audio(self, prompt_id: str, language_code: str, user: AuthenticatedUser) -> Prompt:
        """Retire une langue d'une mission (impossible si des voix ont déjà été reçues dans cette langue)."""
        prompt = await self.prompts.get_or_404(prompt_id)
        audio = await self.prompts.get_audio(prompt_id, language_code)
        if audio is None:
            raise NotFoundError("Cette mission n'a pas de consigne dans cette langue.")
        if audio.recordings_count:
            raise ConflictError("Des voix ont déjà été reçues dans cette langue : dépubliez la mission plutôt.")
        await self.session.delete(audio)
        await self.session.flush()
        await self._log(user, AuditAction.DELETE, prompt, {"language": language_code})
        return await self._reload(prompt_id)

    async def change_status(self, prompt_id: str, status: ContentStatus, user: AuthenticatedUser) -> Prompt:
        """Publie, dépublie ou archive. Une mission ne part sur les téléphones que si elle peut être entendue."""
        prompt = await self._reload(prompt_id)
        current = ContentStatus(prompt.status)
        if status == current:
            return prompt
        if status not in CONTENT_TRANSITIONS[current]:
            raise ConflictError(
                f"Passage de « {current} » à « {status} » impossible.",
                details={"allowed": sorted(CONTENT_TRANSITIONS[current])},
            )
        if status == ContentStatus.PUBLISHED:
            missing = []
            if not prompt.audios:
                missing.append("audios")
            if prompt.kind == PromptKind.DESCRIBE_IMAGE and not prompt.image_url:
                missing.append("imageUrl")
            if missing:
                raise ValidationError(
                    "Une mission doit avoir au moins une consigne audio (et son image pour « décrire ») avant "
                    "d'être publiée.",
                    details={"missing": missing},
                )
        await self.prompts.update(prompt, status=status, updated_by_id=user.id)
        action = {ContentStatus.PUBLISHED: AuditAction.PUBLISH, ContentStatus.UNPUBLISHED: AuditAction.UNPUBLISH}
        await self._log(user, action.get(status, AuditAction.STATUS), prompt)
        return prompt

    async def delete(self, prompt_id: str, user: AuthenticatedUser) -> None:
        """Supprime une mission sans voix ; sinon, l'archiver (les voix restent liées à leur mission)."""
        prompt = await self.prompts.get_or_404(prompt_id)
        if await self.prompts.total_recordings(prompt_id):
            raise ConflictError("Cette mission a déjà des voix : archivez-la plutôt que de la supprimer.")
        await self.prompts.delete(prompt)
        await self._log(user, AuditAction.DELETE, prompt)

    async def _reload(self, prompt_id: str) -> Prompt:
        """Mission avec ses consignes audio à jour."""
        prompt = await self.prompts.get_or_404(prompt_id)
        await self.session.refresh(prompt, ["audios"])
        return prompt

    async def _log(self, user: AuthenticatedUser, action: str, prompt: Prompt, details: dict | None = None) -> None:
        await self.audit.log(
            actor=user.full_name,
            actor_id=user.id,
            action=action,
            module=MODULE,
            resource=(prompt.text_fr or f"{prompt.kind} · {prompt.theme}")[:160],
            ip_address=user.ip,
            details={"id": prompt.id, **(details or {})},
        )


def _mission(prompt: Prompt, audio: PromptAudio, expires_at) -> dict:
    return {
        "id": prompt.id,
        "language_code": audio.language_code,
        "kind": prompt.kind,
        "theme": prompt.theme,
        "image_url": prompt.image_url,
        "audio_url": audio.audio_url,
        "expires_at": expires_at,
    }
