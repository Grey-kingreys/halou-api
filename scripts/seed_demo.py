"""Ce fichier sert à charger des données de démonstration : compte de démo et consignes publiées.

Usage (développement uniquement, après `scripts/init_db.py`) : `uv run python scripts/seed_demo.py`
Idempotent : peut être relancé sans créer de doublon.
Crée, pour chaque langue active : trois consignes « décrire une image » (photos de scripts/demo_images, crédits dans CREDITS.md)
et une consigne texte d'appoint. Crée aussi un compte back-office de démo si DEMO_ADMIN_EMAIL et
DEMO_ADMIN_PASSWORD sont renseignés dans .env (identifiants factices, jamais en dur).
L'audio des consignes est un simple bip : à remplacer par de vraies voix enregistrées par des locuteurs natifs.
"""

import asyncio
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
from app.core.constants import ContentStatus, PromptKind, RoleName
from app.core.security import hash_password
from app.database.models.collection.prompt import Prompt
from app.database.repositories.collection.language_repository import LanguageRepository
from app.database.repositories.common.user_repository import RoleRepository, UserRepository
from app.database.session import dispose_engine, session_scope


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


async def ensure_demo_account() -> None:
    """Crée le compte back-office de démo (super-administrateur) s'il est configuré et absent."""
    email, password = settings.DEMO_ADMIN_EMAIL.lower(), settings.DEMO_ADMIN_PASSWORD
    if not email or not password:
        print("Compte de démo ignoré : DEMO_ADMIN_EMAIL ou DEMO_ADMIN_PASSWORD absent de .env.")
        return
    async with session_scope() as session:
        users = UserRepository(session)
        if await users.get_by_email(email) is not None:
            return
        role = await RoleRepository(session).get_by_name(RoleName.SUPER_ADMIN)
        if role is None:
            sys.exit("Rôles absents : lancer d'abord `uv run python scripts/init_db.py`.")
        await users.create(
            email=email, full_name="Compte de démo", hashed_password=hash_password(password), role_id=role.id
        )
        print(f"Compte de démo créé : {email}")


async def main() -> None:
    """Crée le compte de démo et, par langue, les consignes de démo manquantes (repérées par langue et thème)."""
    if settings.is_production:
        sys.exit("Données de démonstration interdites en production.")
    await ensure_demo_account()
    target = settings.MEDIA_ROOT / "prompts" / "demo"
    (target / "images").mkdir(parents=True, exist_ok=True)
    (target / "bip.wav").write_bytes(beep_wav())
    for theme, *_ in IMAGE_PROMPTS:
        shutil.copyfile(IMAGES_DIR / f"{theme}.jpg", target / "images" / f"{theme}.jpg")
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
    ]
    wanted.append((*TEXT_PROMPT, None, None, None))
    async with session_scope() as session:
        for language in await LanguageRepository(session).list_ordered(active_only=True):
            existing = {
                prompt.theme: prompt
                for prompt in (
                    await session.execute(select(Prompt).where(Prompt.language_code == language.code))
                ).scalars()
            }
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
                    if (prompt.word_fr, prompt.sentence_fr) != (word_fr, sentence_fr):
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
            print(f"{language.name} : {created} consigne(s) de démonstration créée(s), {updated} mise(s) à jour")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
