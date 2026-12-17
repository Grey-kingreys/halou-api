"""Ce fichier sert à gérer les consignes : rédaction, audio, image, publication et distribution aux téléphones."""

from collections.abc import Sequence

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import AuthenticatedUser
from app.core.config import settings
from app.core.constants import CONTENT_TRANSITIONS, AuditAction, ContentStatus, PromptKind
from app.core.exceptions import ConflictError, ValidationError
from app.core.storage import save_public_media
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.prompt import Prompt
from app.database.repositories.collection.language_repository import LanguageRepository
from app.database.repositories.collection.prompt_repository import PromptRepository
from app.schemas.collection.prompt import PromptCreate, PromptUpdate
from app.services.common.audit_service import AuditService


MODULE = "Consignes"


class PromptService:
    """Règles des consignes."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service avec la session de la requête."""
        self.session = session
        self.prompts = PromptRepository(session)
        self.audit = AuditService(session)

    async def tasks_for(self, contributor: Contributor, language_code: str | None, limit: int) -> Sequence[Prompt]:
        """Prochaines consignes à enregistrer, à garder sur le téléphone pour travailler hors connexion."""
        return await self.prompts.next_tasks(
            language_code=language_code or contributor.language_code,
            contributor=contributor,
            limit=min(limit, settings.TASKS_BATCH_MAX),
        )

    async def create(self, payload: PromptCreate, user: AuthenticatedUser) -> Prompt:
        """Crée une consigne en brouillon."""
        await LanguageRepository(self.session).get_or_404(payload.language_code)
        prompt = await self.prompts.create(**payload.model_dump(), created_by_id=user.id, updated_by_id=user.id)
        await self._log(user, AuditAction.CREATE, prompt)
        return prompt

    async def update(self, prompt_id: str, payload: PromptUpdate, user: AuthenticatedUser) -> Prompt:
        """Modifie une consigne."""
        prompt = await self.prompts.get_or_404(prompt_id)
        await self.prompts.update(prompt, **payload.model_dump(exclude_unset=True), updated_by_id=user.id)
        await self._log(user, AuditAction.UPDATE, prompt)
        return prompt

    async def attach_media(self, prompt_id: str, upload: UploadFile, kind: str, user: AuthenticatedUser) -> Prompt:
        """Téléverse la consigne vocale (`audio`) ou l'image (`image`) d'une consigne."""
        prompt = await self.prompts.get_or_404(prompt_id)
        url = await save_public_media(upload, kind, f"prompts/{prompt.language_code}")
        field = "audio_url" if kind == "audio" else "image_url"
        await self.prompts.update(prompt, **{field: url}, updated_by_id=user.id)
        await self._log(user, AuditAction.UPDATE, prompt)
        return prompt

    async def change_status(self, prompt_id: str, status: ContentStatus, user: AuthenticatedUser) -> Prompt:
        """Publie, dépublie ou archive. Une consigne ne part sur les téléphones qu'avec son contenu (image ou texte)."""
        prompt = await self.prompts.get_or_404(prompt_id)
        current = ContentStatus(prompt.status)
        if status == current:
            return prompt
        if status not in CONTENT_TRANSITIONS[current]:
            raise ConflictError(
                f"Passage de « {current} » à « {status} » impossible.",
                details={"allowed": sorted(CONTENT_TRANSITIONS[current])},
            )
        if status == ContentStatus.PUBLISHED:
            # The audio is never required: the spoken instruction is the voice guide of the language
            # (consigne_mission). Something must be shown though: the picture, or a text for the other kinds.
            texts = (prompt.text_native, prompt.text_fr)
            if prompt.kind != PromptKind.DESCRIBE_IMAGE and not any(text and text.strip() for text in texts):
                raise ValidationError(
                    "Cette consigne doit avoir un texte (dans la langue ou en français) avant d'être publiée.",
                    details={"missing": ["textFr"]},
                )
            if prompt.kind == PromptKind.DESCRIBE_IMAGE and not prompt.image_url:
                raise ValidationError(
                    "Une consigne image doit avoir son image avant d'être publiée.", details={"missing": ["imageUrl"]}
                )
            if prompt.kind == PromptKind.DESCRIBE_IMAGE:
                missing = [
                    field
                    for field, value in (("wordFr", prompt.word_fr), ("sentenceFr", prompt.sentence_fr))
                    if not (value and value.strip())
                ]
                if missing:
                    raise ValidationError(
                        "Une consigne image doit avoir son mot et sa phrase en français avant d'être publiée.",
                        details={"missing": missing},
                    )
        await self.prompts.update(prompt, status=status, updated_by_id=user.id)
        action = {ContentStatus.PUBLISHED: AuditAction.PUBLISH, ContentStatus.UNPUBLISHED: AuditAction.UNPUBLISH}
        await self._log(user, action.get(status, AuditAction.STATUS), prompt)
        return prompt

    async def delete(self, prompt_id: str, user: AuthenticatedUser) -> None:
        """Supprime une consigne sans voix ; sinon, l'archiver (les voix restent liées à leur consigne)."""
        prompt = await self.prompts.get_or_404(prompt_id)
        if prompt.recordings_count:
            raise ConflictError("Cette consigne a déjà des voix : archivez-la plutôt que de la supprimer.")
        await self.prompts.delete(prompt)
        await self._log(user, AuditAction.DELETE, prompt)

    async def _log(self, user: AuthenticatedUser, action: str, prompt: Prompt) -> None:
        await self.audit.log(
            actor=user.full_name,
            actor_id=user.id,
            action=action,
            module=MODULE,
            resource=f"{prompt.language_code} · {prompt.text_fr or prompt.kind}"[:160],
            ip_address=user.ip,
            details={"id": prompt.id},
        )
