"""Ce fichier sert à gérer les langues, les guides vocaux, les listes de choix et le paquet hors connexion."""

from collections.abc import Sequence

from fastapi import UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.authentication import AuthenticatedUser
from app.core.config import settings
from app.core.constants import (
    AGE_RANGE_LABELS,
    GENDER_LABELS,
    PROMPT_KIND_LABELS,
    REGION_LABELS,
    REJECTION_REASON_LABELS,
    THEMES,
    VOICE_GUIDE_KEYS,
    AuditAction,
    ConsentMethod,
)
from app.core.exceptions import ConflictError, NotFoundError, ValidationError
from app.core.storage import save_public_media
from app.database.models.collection.language import Language, VoiceGuide
from app.database.repositories.collection.language_repository import LanguageRepository, VoiceGuideRepository
from app.schemas.collection.language import LanguageCreate, LanguageUpdate
from app.services.common.audit_service import AuditService


MODULE = "Langues"


def profile_options() -> dict:
    """Toutes les listes de choix de l'application, avec leur icône et leur guide vocal.

    Returns:
        Le contenu de `ProfileOptionsOut`.
    """

    def opts(labels: dict, prefix: str) -> list[dict]:
        return [
            {"code": str(code), "label": label, "icon": f"{prefix}-{code}", "voice_guide_key": f"{prefix}_{code}"}
            for code, label in labels.items()
        ]

    return {
        "age_ranges": opts(AGE_RANGE_LABELS, "age"),
        "genders": opts(GENDER_LABELS, "genre"),
        "regions": opts(REGION_LABELS, "region"),
        "consent_methods": [
            {"code": ConsentMethod.VOICE, "label": "Dire « oui »", "icon": "micro", "voice_guide_key": None},
            {"code": ConsentMethod.BUTTON, "label": "Bouton vert", "icon": "bouton-vert", "voice_guide_key": None},
        ],
        "rejection_reasons": opts(REJECTION_REASON_LABELS, "raison"),
        "prompt_kinds": opts(PROMPT_KIND_LABELS, "consigne"),
        "themes": opts(THEMES, "theme"),
        "voice_guide_keys": VOICE_GUIDE_KEYS,
    }


class LanguageService:
    """Règles des langues et des guides vocaux."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service avec la session de la requête."""
        self.session = session
        self.languages = LanguageRepository(session)
        self.guides = VoiceGuideRepository(session)
        self.audit = AuditService(session)

    async def list(self, *, active_only: bool = True) -> Sequence[Language]:
        """Langues (pour l'application : actives et avec l'audio de leur nom, sinon le bouton serait muet)."""
        return await self.languages.list_ordered(active_only=active_only)

    async def get_active(self, code: str) -> Language:
        """Langue active, ou 404 (une langue désactivée n'accepte plus de voix)."""
        language = await self.languages.get(code)
        if language is None or not language.is_active:
            raise NotFoundError("Langue introuvable ou fermée à la collecte.", details={"code": code})
        return language

    async def pack(self, code: str) -> dict:
        """Paquet hors connexion d'une langue : guides vocaux et listes de choix."""
        language = await self.get_active(code)
        if language.name_audio_url is None:
            raise NotFoundError("Langue introuvable ou fermée à la collecte.", details={"code": code})
        guides = {g.key: g.audio_url for g in await self.guides.for_language(code)}
        return {
            "language": language,
            "voice_guides": guides,
            "missing_voice_guides": sorted(set(VOICE_GUIDE_KEYS) - set(guides)),
            "options": profile_options(),
            "consent_version": settings.CONSENT_VERSION,
        }

    # ------------------------------------------------------------------ back-office
    async def create(self, payload: LanguageCreate, user: AuthenticatedUser) -> Language:
        """Ajoute une langue."""
        if await self.languages.get(payload.code) is not None:
            raise ConflictError("Cette langue existe déjà.", details={"code": payload.code})
        if payload.is_active:
            self._require_name_audio(payload.code, None)
        language = await self.languages.create(**payload.model_dump())
        await self._log(user, AuditAction.CREATE, language.name)
        return language

    async def update(self, code: str, payload: LanguageUpdate, user: AuthenticatedUser) -> Language:
        """Modifie une langue (désactiver = fermer la collecte sans rien supprimer)."""
        language = await self.languages.get_or_404(code)
        if payload.is_active:
            self._require_name_audio(code, language.name_audio_url)
        await self.languages.update(language, **payload.model_dump(exclude_unset=True))
        await self._log(user, AuditAction.UPDATE, language.name)
        return language

    async def put_name_audio(self, code: str, upload: UploadFile, user: AuthenticatedUser) -> Language:
        """Téléverse (ou remplace) l'audio du nom de la langue."""
        language = await self.languages.get_or_404(code)
        url = await save_public_media(upload, "audio", f"languages/{code}")
        await self.languages.update(language, name_audio_url=url)
        await self._log(user, AuditAction.UPDATE, f"{code}/nom")
        return language

    async def delete_name_audio(self, code: str, user: AuthenticatedUser) -> Language:
        """Retire l'audio du nom ; refusé tant que la langue est active (son bouton serait muet)."""
        language = await self.languages.get_or_404(code)
        if language.is_active:
            raise ValidationError(
                "Fermez d'abord la langue : une langue ouverte doit garder l'audio de son nom.",
                details={"code": code, "missing": ["nameAudio"]},
            )
        await self.languages.update(language, name_audio_url=None)
        await self._log(user, AuditAction.DELETE, f"{code}/nom")
        return language

    @staticmethod
    def _require_name_audio(code: str, name_audio_url: str | None) -> None:
        """Refuse d'ouvrir une langue dont le nom n'a pas été enregistré."""
        if name_audio_url is None:
            raise ValidationError(
                "Impossible d'ouvrir cette langue : enregistrez d'abord l'audio de son nom, dit dans la langue.",
                details={"code": code, "missing": ["nameAudio"]},
            )

    async def list_guides(self, code: str) -> Sequence[VoiceGuide]:
        """Guides vocaux d'une langue."""
        await self.languages.get_or_404(code)
        return await self.guides.for_language(code)

    async def put_guide(
        self, code: str, key: str, upload: UploadFile, transcript: str | None, user: AuthenticatedUser
    ) -> VoiceGuide:
        """Téléverse (ou remplace) le guide vocal `key` d'une langue."""
        await self.languages.get_or_404(code)
        if key not in VOICE_GUIDE_KEYS and not key.startswith(
            ("age_", "genre_", "region_", "raison_", "theme_", "consigne_")
        ):
            raise ValidationError(
                "Clé de guide vocal inconnue.", details={"key": key, "allowed": sorted(VOICE_GUIDE_KEYS)}
            )
        url = await save_public_media(upload, "audio", f"guides/{code}")
        guide = await self.guides.get_by_key(code, key)
        if guide is None:
            guide = await self.guides.create(language_code=code, key=key, audio_url=url, transcript=transcript)
        else:
            await self.guides.update(guide, audio_url=url, transcript=transcript)
        await self._log(user, AuditAction.UPDATE, f"{code}/{key}")
        return guide

    async def delete_guide(self, code: str, key: str, user: AuthenticatedUser) -> None:
        """Supprime un guide vocal."""
        guide = await self.guides.get_by_key(code, key)
        if guide is None:
            raise NotFoundError("Guide vocal introuvable.", details={"key": key})
        await self.guides.delete(guide)
        await self._log(user, AuditAction.DELETE, f"{code}/{key}")

    async def _log(self, user: AuthenticatedUser, action: str, resource: str) -> None:
        await self.audit.log(
            actor=user.full_name, actor_id=user.id, action=action, module=MODULE, resource=resource, ip_address=user.ip
        )
