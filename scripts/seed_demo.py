"""Ce fichier sert à charger des données de démonstration : compte de démo et missions publiées.

Usage (développement uniquement, après `scripts/init_db.py`) : `uv run python scripts/seed_demo.py`
Idempotent : peut être relancé sans créer de doublon (une mission est repérée par son texte français, et une
langue ajoutée depuis le dernier lancement reçoit ses consignes).
Crée dix missions, chacune avec sa consigne dans toutes les langues actives : cinq « décrire une image »
(illustrations de scripts/demo_images) et cinq sans image. Crée aussi un compte back-office de démo si
DEMO_ADMIN_EMAIL et DEMO_ADMIN_PASSWORD sont renseignés dans .env (identifiants factices, jamais en dur).
Les consignes audio sont un simple bip : à remplacer par de vraies voix enregistrées par des locuteurs natifs.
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

from sqlalchemy import select

from app.core.config import settings
from app.core.constants import ContentStatus, PromptKind, RoleName
from app.core.security import hash_password
from app.database.models.collection.prompt import Prompt, PromptAudio
from app.database.repositories.collection.language_repository import LanguageRepository
from app.database.repositories.common.user_repository import RoleRepository, UserRepository
from app.database.session import dispose_engine, session_scope


IMAGES_DIR = Path(__file__).resolve().parent / "demo_images"

# (type, thème, texte français, illustration de IMAGES_DIR ou None)
MISSIONS = (
    (PromptKind.DESCRIBE_IMAGE, "vie_quotidienne", "Que voyez-vous dans cette maison ?", "home"),
    (PromptKind.DESCRIBE_IMAGE, "marche", "Que voyez-vous au marché ?", "market"),
    (PromptKind.DESCRIBE_IMAGE, "agriculture", "Que voyez-vous dans ce champ ?", "farm"),
    (PromptKind.DESCRIBE_IMAGE, "sante", "Que voyez-vous au centre de santé ?", "health"),
    (PromptKind.DESCRIBE_IMAGE, "transport", "Que voyez-vous sur cette route ?", "transport"),
    (PromptKind.REPEAT, "salutations", "Répétez : « Bonjour, comment allez-vous ? »", None),
    (PromptKind.REPEAT, "sante", "Répétez : « Il faut laver les mains avec du savon. »", None),
    (PromptKind.REPEAT, "marche", "Répétez : « Combien coûte le kilo de riz ? »", None),
    (PromptKind.REPEAT, "transport", "Répétez : « Le taxi part à quelle heure ? »", None),
    (PromptKind.ANSWER, "agriculture", "Que plantez-vous quand la pluie arrive ?", None),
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


async def ensure_demo_account() -> None:
    """Crée le compte back-office de démo (administrateur) s'il est configuré et absent."""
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
    """Crée le compte de démo, les missions manquantes et leurs consignes dans chaque langue active."""
    if settings.is_production:
        sys.exit("Données de démonstration interdites en production.")
    await ensure_demo_account()
    target = settings.MEDIA_ROOT / "missions" / "demo"
    (target / "images").mkdir(parents=True, exist_ok=True)
    (target / "bip.wav").write_bytes(beep_wav())
    audio_url = f"{settings.MEDIA_URL}/missions/demo/bip.wav"
    async with session_scope() as session:
        languages = await LanguageRepository(session).list_ordered(active_only=True)
        created = added = 0
        for kind, theme, text, image in MISSIONS:
            text_fr = f"[démo] {text}"
            mission = (await session.execute(select(Prompt).where(Prompt.text_fr == text_fr))).scalar_one_or_none()
            if mission is None:
                image_url = None
                if image:
                    shutil.copyfile(IMAGES_DIR / f"{image}.svg", target / "images" / f"{image}.svg")
                    image_url = f"{settings.MEDIA_URL}/missions/demo/images/{image}.svg"
                mission = Prompt(
                    kind=kind,
                    theme=theme,
                    text_fr=text_fr,
                    image_url=image_url,
                    quota=settings.MISSION_DEFAULT_QUOTA,
                    status=ContentStatus.PUBLISHED,
                )
                session.add(mission)
                await session.flush()
                created += 1
            await session.refresh(mission, ["audios"])
            for language in languages:
                if mission.audio_for(language.code) is None:
                    session.add(PromptAudio(prompt_id=mission.id, language_code=language.code, audio_url=audio_url))
                    added += 1
        print(f"{created} mission(s) créée(s), {added} consigne(s) ajoutée(s) dans {len(languages)} langue(s)")
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
