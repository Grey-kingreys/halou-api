"""Ce fichier sert à lire et écrire les langues et leurs guides vocaux."""

from collections.abc import Sequence

from sqlalchemy import select

from app.core.constants import VOICE_GUIDE_KEYS
from app.database.models.collection.language import Language, VoiceGuide
from app.database.repositories.base import BaseRepository


class LanguageRepository(BaseRepository[Language]):
    """Accès aux langues."""

    model = Language
    label = "Langue"

    async def list_ordered(self, *, active_only: bool) -> Sequence[Language]:
        """Langues triées pour l'écran d'accueil (côté application : actives et avec l'audio de leur nom)."""
        stmt = select(Language).order_by(Language.sort_order, Language.name)
        if active_only:
            stmt = stmt.where(Language.is_active.is_(True), Language.name_audio_url.is_not(None))
        return (await self.session.execute(stmt)).scalars().all()


class VoiceGuideRepository(BaseRepository[VoiceGuide]):
    """Accès aux guides vocaux."""

    model = VoiceGuide
    label = "Guide vocal"

    async def for_language(self, language_code: str) -> Sequence[VoiceGuide]:
        """Guides vocaux actuels d'une langue, triés par clé (les anciennes clés restent en base mais sont ignorées)."""
        stmt = (
            select(VoiceGuide)
            .where(VoiceGuide.language_code == language_code, VoiceGuide.key.in_(VOICE_GUIDE_KEYS))
            .order_by(VoiceGuide.key)
        )
        return (await self.session.execute(stmt)).scalars().all()

    async def get_by_key(self, language_code: str, key: str) -> VoiceGuide | None:
        """Guide vocal d'une langue par sa clé."""
        stmt = select(VoiceGuide).where(VoiceGuide.language_code == language_code, VoiceGuide.key == key)
        return (await self.session.execute(stmt)).scalar_one_or_none()
