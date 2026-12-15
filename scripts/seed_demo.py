"""Ce fichier sert à charger des consignes de démonstration publiées, pour que le front teste le parcours complet.

Usage (développement uniquement) : `uv run python scripts/seed_demo.py`
L'audio des consignes est un simple bip : à remplacer par de vraies voix enregistrées par des locuteurs natifs.
"""

import asyncio
import io
import math
import struct
import sys
import wave
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.core.constants import ContentStatus, PromptKind
from app.database.models.collection.prompt import Prompt
from app.database.repositories.collection.language_repository import LanguageRepository
from app.database.repositories.collection.prompt_repository import PromptRepository
from app.database.session import dispose_engine, session_scope


DEMO = (
    (PromptKind.REPEAT, "salutations", "Bonjour, comment allez-vous ?"),
    (PromptKind.REPEAT, "famille", "Ma mère prépare le repas."),
    (PromptKind.REPEAT, "nombres", "J'ai acheté trois sacs de riz."),
    (PromptKind.ANSWER, "sante", "Que faites-vous quand un enfant a de la fièvre ?"),
    (PromptKind.FREE_SPEECH, "contes", "Racontez un proverbe que vous aimez."),
)


def beep_wav() -> bytes:
    """Bip de 0,6 s à 660 Hz (16 kHz mono)."""
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(16000)
        frames = (struct.pack("<h", int(8000 * math.sin(2 * math.pi * 660 * i / 16000))) for i in range(9600))
        wav.writeframes(b"".join(frames))
    return buffer.getvalue()


async def main() -> None:
    """Crée cinq consignes publiées par langue (une seule fois)."""
    if settings.is_production:
        sys.exit("Données de démonstration interdites en production.")
    target = settings.MEDIA_ROOT / "prompts" / "demo"
    target.mkdir(parents=True, exist_ok=True)
    (target / "bip.wav").write_bytes(beep_wav())
    audio_url = f"{settings.MEDIA_URL}/prompts/demo/bip.wav"
    async with session_scope() as session:
        prompts = PromptRepository(session)
        for language in await LanguageRepository(session).list_ordered(active_only=True):
            if await prompts.count(language_code=language.code):
                continue
            for kind, theme, text_fr in DEMO:
                session.add(
                    Prompt(
                        language_code=language.code,
                        kind=kind,
                        theme=theme,
                        text_fr=f"[démo] {text_fr}",
                        audio_url=audio_url,
                        status=ContentStatus.PUBLISHED,
                    )
                )
            print(f"{language.name} : {len(DEMO)} consignes de démonstration")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
