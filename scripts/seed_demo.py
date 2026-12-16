"""Ce fichier sert à charger des données de démonstration : compte de démo et consignes publiées.

Usage (développement uniquement, après `scripts/init_db.py`) : `uv run python scripts/seed_demo.py`
Idempotent : peut être relancé sans créer de doublon.
Crée, pour chaque langue active : trois consignes « décrire une image » (photos de scripts/demo_images, crédits dans CREDITS.md)
et une consigne texte d'appoint. Crée aussi un compte back-office de démo si DEMO_ADMIN_EMAIL et
DEMO_ADMIN_PASSWORD sont renseignés dans .env (identifiants factices, jamais en dur).
L'audio des consignes est un simple bip : à remplacer par de vraies voix enregistrées par des locuteurs natifs.
"""

import asyncio
import hashlib
import io
import math
import random
import shutil
import struct
import sys
import uuid
import wave
from datetime import timedelta
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import UploadFile
from sqlalchemy import select, update

from app.core.config import settings
from app.core.constants import (
    AgeRange,
    ConsentMethod,
    ContentStatus,
    Gender,
    PromptKind,
    RecordingStatus,
    Region,
    RejectionReason,
    RoleName,
    Vote,
)
from app.core.security import hash_password
from app.core.storage import save_recording
from app.database.base import utcnow
from app.database.models.collection.account import Account
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.prompt import Prompt
from app.database.models.collection.recording import Recording, Validation
from app.database.repositories.collection.language_repository import LanguageRepository
from app.database.repositories.common.user_repository import RoleRepository, UserRepository
from app.database.session import dispose_engine, session_scope
from app.services.collection.contributor_service import hash_device_token
from app.services.collection.points_service import PointsService


IMAGES_DIR = Path(__file__).resolve().parent / "demo_images"
DEMO_SEED = 20261216
DEMO_NAMESPACE = uuid.UUID("6b1c7e0e-3f4a-4c52-9a6e-5d0a1b2c3d4e")
DEMO_CONTRIBUTORS = 40
DEMO_RECORDINGS = 300
DEMO_DAYS = 30
# Share of each recording status among the demo voices (sums to DEMO_RECORDINGS)
STATUS_MIX = (
    (RecordingStatus.VALIDATED, 165),
    (RecordingStatus.PENDING, 75),
    (RecordingStatus.REJECTED, 45),
    (RecordingStatus.WITHDRAWN, 15),
)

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


async def seed_demo_voices() -> None:
    """Crée des contributeurs, des voix antidatées avec audio, leurs avis et leurs points (idempotent).

    Tout est déterministe (graine fixe, identifiants dérivés de la position) : un contributeur ou une voix déjà
    présent est sauté, donc une deuxième exécution ne crée rien.
    """
    rng = random.Random(DEMO_SEED)
    now = utcnow()
    created_contributors = created_recordings = 0
    async with session_scope() as session:
        languages = [lang.code for lang in await LanguageRepository(session).list_ordered(active_only=True)]
        if not languages:
            return
        prompts = {code: [] for code in languages}
        for prompt in (await session.execute(select(Prompt).where(Prompt.status == ContentStatus.PUBLISHED))).scalars():
            if prompt.language_code in prompts:
                prompts[prompt.language_code].append(prompt.id)
        known_contributors = set((await session.execute(select(Contributor.id))).scalars())
        known_recordings = set((await session.execute(select(Recording.id))).scalars())

        people: list[Contributor] = []
        for i in range(DEMO_CONTRIBUTORS):
            person_id = _demo_id("contributor", i)
            joined = now - timedelta(days=rng.uniform(DEMO_DAYS, DEMO_DAYS + 10))
            profile = {
                "age_range": rng.choice(list(AgeRange)),
                "gender": rng.choices(list(Gender), weights=(48, 46, 6))[0],
                "region": rng.choices(list(Region), weights=(30, 14, 18, 18, 16, 4))[0],
            }
            account_id = _demo_id("account", i) if i % 4 == 0 else None
            person = Contributor(
                id=person_id,
                token_hash=hash_device_token(f"demo-device-{i}"),
                language_code=languages[i % len(languages)],
                consent_method=ConsentMethod.BUTTON,
                consent_version=settings.CONSENT_VERSION,
                consent_given_at=joined,
                last_seen_at=now - timedelta(hours=rng.uniform(0, 72)),
                account_id=account_id,
                created_at=joined,
                **profile,
            )
            people.append(person)
            if person_id in known_contributors:
                continue
            if account_id:
                session.add(Account(id=account_id, phone=f"+2246200{i:05d}", created_at=joined))
                await session.flush()
            session.add(person)
            created_contributors += 1
        await session.flush()

        statuses = [status for status, count in STATUS_MIX for _ in range(count)]
        rng.shuffle(statuses)
        offsets = list(range(DEMO_DAYS - 1, -1, -1)) + rng.choices(
            range(DEMO_DAYS), weights=[DEMO_DAYS - d for d in range(DEMO_DAYS)], k=DEMO_RECORDINGS - DEMO_DAYS
        )
        for n, (status, offset) in enumerate(zip(statuses, offsets, strict=True)):
            author = rng.choice(people)
            peers = rng.sample([p for p in people if p.language_code == author.language_code and p.id != author.id], 5)
            duration_ms = rng.randint(3000, 12000)
            freq = rng.choice(range(220, 880, 20))
            at = now - timedelta(days=offset, hours=rng.uniform(0, 20))
            yes, no = {
                RecordingStatus.VALIDATED: (3 + rng.randint(0, 1), rng.randint(0, 1)),
                RecordingStatus.REJECTED: (rng.randint(0, 1), 3 + rng.randint(0, 1)),
                RecordingStatus.PENDING: (rng.randint(0, 2), rng.randint(0, 2)),
                RecordingStatus.WITHDRAWN: (0, 0),
            }[status]
            reasons = rng.choices(list(RejectionReason), k=no)
            recording_id = _demo_id("recording", n)
            if recording_id in known_recordings:
                continue
            path, mime, size, digest = None, "audio/wav", 0, hashlib.sha256(b"").hexdigest()
            if status != RecordingStatus.WITHDRAWN:
                upload = UploadFile(file=io.BytesIO(tone_wav(duration_ms / 1000, freq, 8000)), filename=f"{n}.wav")
                stored = await save_recording(upload, author.language_code, recording_id, at.strftime("%Y/%m"))
                path, mime, size, digest = stored.relative_path, stored.mime_type, stored.size_bytes, stored.sha256
            own_prompts = prompts[author.language_code]
            session.add(
                Recording(
                    id=recording_id,
                    contributor_id=author.id,
                    prompt_id=rng.choice(own_prompts) if own_prompts else None,
                    language_code=author.language_code,
                    status=status,
                    audio_path=path,
                    mime_type=mime,
                    size_bytes=size,
                    duration_ms=duration_ms,
                    checksum_sha256=digest,
                    recorded_at=at,
                    received_at=at,
                    speaker_age_range=author.age_range,
                    speaker_gender=author.gender,
                    speaker_region=author.region,
                    votes_yes=yes,
                    votes_no=no,
                    created_at=at,
                    updated_at=at,
                )
            )
            await session.flush()
            for k, listener in enumerate(peers[: yes + no]):
                is_yes = k < yes
                session.add(
                    Validation(
                        id=_demo_id("validation", n * 10 + k),
                        recording_id=recording_id,
                        contributor_id=listener.id,
                        vote=Vote.YES if is_yes else Vote.NO,
                        reason=None if is_yes else reasons[k - yes],
                        created_at=at + timedelta(minutes=rng.randint(5, 600)),
                    )
                )
            await session.flush()
            if status == RecordingStatus.VALIDATED:
                await PointsService(session).award_for_validated(await session.get(Recording, recording_id))
            created_recordings += 1
    print(f"Voix de démonstration : {created_contributors} contributeur(s) et {created_recordings} voix créés")


def _demo_id(kind: str, index: int) -> str:
    """Deterministic identifier of a demo row, so a rerun finds what it already created."""
    return str(uuid.uuid5(DEMO_NAMESPACE, f"{kind}-{index}"))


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
    await seed_demo_voices()
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
