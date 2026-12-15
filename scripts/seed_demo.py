"""Ce fichier sert à charger les missions de démonstration, pour que le front teste le parcours complet.

Usage (développement uniquement) : `uv run python scripts/seed_demo.py`
Les consignes audio sont un simple bip et les images des aplats de couleur : à remplacer par les vraies
consignes enregistrées par des locuteurs natifs (cahier des charges §10) et de vraies photos.
"""

import asyncio
import io
import math
import struct
import sys
import wave
import zlib
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings
from app.core.constants import ContentStatus, PromptKind
from app.database.models.collection.prompt import Prompt, PromptAudio
from app.database.repositories.collection.language_repository import LanguageRepository
from app.database.repositories.collection.prompt_repository import PromptRepository
from app.database.session import dispose_engine, session_scope


DEMO = (
    (PromptKind.DESCRIBE_IMAGE, "marche", "Dites ce que vous voyez au marché.", (230, 126, 34)),
    (PromptKind.DESCRIBE_IMAGE, "transport", "Dites ce que vous voyez sur cette route.", (52, 73, 94)),
    (PromptKind.DESCRIBE_IMAGE, "agriculture", "Dites ce que fait cette personne dans le champ.", (39, 174, 96)),
    (PromptKind.DESCRIBE_IMAGE, "sante", "Dites ce qui se passe au centre de santé.", (41, 128, 185)),
    (PromptKind.REPEAT, "sante", "Répétez : « Il faut laver les mains avec du savon. »", None),
    (PromptKind.REPEAT, "marche", "Répétez : « Combien coûte le kilo de riz ? »", None),
    (PromptKind.REPEAT, "transport", "Répétez : « Le taxi part à quelle heure ? »", None),
    (PromptKind.REPEAT, "agriculture", "Répétez : « La pluie est arrivée, on peut semer. »", None),
    (PromptKind.ANSWER, "sante", "Que faites-vous quand un enfant a de la fièvre ?", None),
    (PromptKind.FREE_SPEECH, "contes", "Racontez un proverbe que vous aimez.", None),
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


def flat_png(rgb: tuple[int, int, int], size: int = 64) -> bytes:
    """Image PNG unie (aucune dépendance)."""
    row = b"\x00" + bytes(rgb) * size
    raw = row * size

    def chunk(tag: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    header = struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


async def main() -> None:
    """Crée les dix missions de démonstration, publiées dans toutes les langues actives (une seule fois)."""
    if settings.is_production:
        sys.exit("Données de démonstration interdites en production.")
    folder = settings.MEDIA_ROOT / "missions" / "demo"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "bip.wav").write_bytes(beep_wav())
    audio_url = f"{settings.MEDIA_URL}/missions/demo/bip.wav"
    async with session_scope() as session:
        if await PromptRepository(session).count():
            print("Missions déjà présentes : rien à faire.")
            return
        languages = await LanguageRepository(session).list_ordered(active_only=True)
        for index, (kind, theme, text_fr, color) in enumerate(DEMO, start=1):
            image_url = None
            if color:
                (folder / f"image-{index}.png").write_bytes(flat_png(color))
                image_url = f"{settings.MEDIA_URL}/missions/demo/image-{index}.png"
            mission = Prompt(
                kind=kind,
                theme=theme,
                text_fr=f"[démo] {text_fr}",
                image_url=image_url,
                quota=settings.MISSION_DEFAULT_QUOTA,
                status=ContentStatus.PUBLISHED,
            )
            session.add(mission)
            await session.flush()
            for language in languages:
                session.add(PromptAudio(prompt_id=mission.id, language_code=language.code, audio_url=audio_url))
        print(f"{len(DEMO)} missions de démonstration, dans {len(languages)} langues")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
