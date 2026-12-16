"""Ce fichier sert à créer les missions (consignes publiées) de démonstration, avec leurs images et leur audio.

Utilisé par `scripts/seed_demo.py` (développement) et par `scripts/init_db.py` quand DEMO_MISSIONS=true.
Idempotent : une consigne déjà présente (repérée par langue et thème) n'est jamais dupliquée.
Par langue active : trois consignes « décrire une image » (photos de scripts/demo_images, crédits dans CREDITS.md)
et une consigne « écouter et répéter ». L'audio des consignes est un simple bip : à remplacer par de vraies voix.
Crée uniquement des consignes : jamais de contributeur, de voix, de vote ni de compte.
"""

import io
import math
import shutil
import struct
import sys
import wave
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select, update

from app.core.config import settings
from app.core.constants import ContentStatus, PromptKind
from app.database.models.collection.prompt import Prompt
from app.database.repositories.collection.language_repository import LanguageRepository
from app.database.session import session_scope


IMAGES_DIR = Path(__file__).resolve().parent / "demo_images"

# (theme, instruction, French word, French sentence) ; each theme has a photo IMAGES_DIR / f"{theme}.jpg"
# (credits in demo_images/CREDITS.md). Word and sentence are the dataset labels of the voices recorded on it.
IMAGE_PROMPTS = (
    ("chaise", "Décrivez cette chaise.", "chaise", "Une chaise en bois."),
    ("riz", "Décrivez ces grains de riz.", "riz", "Des grains de riz de plusieurs couleurs."),
    ("visage", "Décrivez ce visage.", "visage", "Le visage d'une femme qui sourit."),
)
# Themes of the former SVG illustrations: unpublished (not deleted) so existing voices keep their prompt
RETIRED_THEMES = ("home", "market", "farm", "health", "transport")
TEXT_PROMPT = (PromptKind.REPEAT, "salutations", "Bonjour, comment allez-vous ?")


def tone_wav(seconds: float = 0.6, freq: int = 660, rate: int = 16000) -> bytes:
    """Sine tone as a mono 16-bit WAV (`freq` is an integer so one second of samples tiles exactly)."""
    cycle = b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * freq * i / rate))) for i in range(rate))
    count = int(seconds * rate)
    frames = (cycle * (count // rate + 1))[: count * 2]
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        wav.writeframes(frames)
    return buffer.getvalue()


def beep_wav() -> bytes:
    """Bip de 0,6 s à 660 Hz (16 kHz mono)."""
    return tone_wav()


def _write_media() -> tuple[bool, set[str]]:
    """Écrit le bip et les images dans MEDIA_ROOT/prompts/demo ; un fichier non écrit est signalé et sauté.

    Returns:
        (bip écrit, thèmes dont l'image est écrite).
    """
    target = settings.MEDIA_ROOT / "prompts" / "demo"
    beep_ok = False
    images_ok: set[str] = set()
    try:
        (target / "images").mkdir(parents=True, exist_ok=True)
    except OSError as error:
        print(f"Dossier des consignes de démonstration non créé ({error}) : vérifier le volume média.")
        return beep_ok, images_ok
    try:
        (target / "bip.wav").write_bytes(beep_wav())
        beep_ok = True
    except OSError as error:
        print(f"Audio de démonstration bip.wav non écrit ({error}) : vérifier le volume média.")
    for theme, *_ in IMAGE_PROMPTS:
        try:
            shutil.copyfile(IMAGES_DIR / f"{theme}.jpg", target / "images" / f"{theme}.jpg")
            images_ok.add(theme)
        except OSError as error:
            print(f"Image de démonstration {theme}.jpg non copiée ({error}) : vérifier le volume média.")
    return beep_ok, images_ok


async def ensure_demo_missions(*, refresh_existing: bool = False) -> int:
    """Crée les consignes de démonstration manquantes dans chaque langue active (idempotent).

    Args:
        refresh_existing: si vrai (seed_demo), remet à jour mot et phrase des consignes déjà présentes et dépublie
            les anciens thèmes ; si faux (démarrage du conteneur), une consigne existante n'est jamais modifiée.

    Returns:
        Le nombre de consignes créées.
    """
    beep_ok, images_ok = _write_media()
    if not beep_ok:
        print("Missions de démonstration non créées : l'audio est indisponible.")
        return 0
    audio_url = f"{settings.MEDIA_URL}/prompts/demo/bip.wav"
    wanted = [
        (
            PromptKind.DESCRIBE_IMAGE,
            theme,
            text,
            f"{settings.MEDIA_URL}/prompts/demo/images/{theme}.jpg",
            word,
            sentence,
        )
        for theme, text, word, sentence in IMAGE_PROMPTS
        if theme in images_ok
    ]
    wanted.append((*TEXT_PROMPT, None, None, None))
    total = 0
    async with session_scope() as session:
        for language in await LanguageRepository(session).list_ordered(active_only=True):
            existing = {
                prompt.theme: prompt
                for prompt in (
                    await session.execute(select(Prompt).where(Prompt.language_code == language.code))
                ).scalars()
            }
            if refresh_existing:
                await session.execute(
                    update(Prompt)
                    .where(
                        Prompt.language_code == language.code,
                        Prompt.theme.in_(RETIRED_THEMES),
                        Prompt.status == ContentStatus.PUBLISHED,
                    )
                    .values(status=ContentStatus.UNPUBLISHED)
                )
            created = updated = 0
            for kind, theme, text_fr, image_url, word_fr, sentence_fr in wanted:
                if theme in existing:
                    prompt = existing[theme]
                    if refresh_existing and (prompt.word_fr, prompt.sentence_fr) != (word_fr, sentence_fr):
                        prompt.word_fr, prompt.sentence_fr = word_fr, sentence_fr
                        updated += 1
                    continue
                session.add(
                    Prompt(
                        language_code=language.code,
                        kind=kind,
                        theme=theme,
                        text_fr=f"[démo] {text_fr}",
                        audio_url=audio_url,
                        image_url=image_url,
                        word_fr=word_fr,
                        sentence_fr=sentence_fr,
                        status=ContentStatus.PUBLISHED,
                    )
                )
                created += 1
            total += created
            print(f"{language.name} : {created} consigne(s) de démonstration créée(s), {updated} mise(s) à jour")
    return total
