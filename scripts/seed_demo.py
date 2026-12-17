"""Ce fichier sert à charger des données de démonstration : compte de démo et consignes publiées.

Usage (développement uniquement, après `scripts/init_db.py`) : `uv run python scripts/seed_demo.py`
Idempotent : peut être relancé sans créer de doublon.
Crée, pour chaque langue active : trois consignes « décrire une image » (photos de scripts/demo_images, crédits dans CREDITS.md)
et une consigne texte d'appoint. Crée aussi un compte back-office de démo si DEMO_ADMIN_EMAIL et
DEMO_ADMIN_PASSWORD sont renseignés dans .env (identifiants factices, jamais en dur).
L'audio des consignes est un simple bip : à remplacer par de vraies voix enregistrées par des locuteurs natifs.
Finally adds cases the Moderation page must spot: a suspicious account, a pair of cross validators and two
flagged voices; then reward offers and a few point exchange requests in each status.
Creates a demo collaborator account if DEMO_COLLABORATOR_PASSWORD is set (none otherwise), with three campaigns in
different statuses, among them "50 heures de soussou sur la santé".
"""

import asyncio
import hashlib
import io
import random
import sys
import uuid
from datetime import datetime, timedelta
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fastapi import UploadFile
from sqlalchemy import select

from app.core.config import settings
from app.core.constants import (
    AgeRange,
    CampaignStatus,
    ConsentMethod,
    ContentStatus,
    FlagReason,
    FlagStatus,
    Gender,
    MobileOperator,
    RecordingStatus,
    RedemptionStatus,
    Region,
    RejectionReason,
    RewardKind,
    RoleName,
    Vote,
)
from app.core.security import hash_password
from app.core.storage import save_recording
from app.database.base import utcnow
from app.database.models.collection.account import Account
from app.database.models.collection.campaign import Campaign
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.prompt import Prompt
from app.database.models.collection.recording import Recording, RecordingFlag, Validation
from app.database.models.collection.reward import Redemption, RewardOffer
from app.database.models.common.user import User
from app.database.repositories.collection.language_repository import LanguageRepository
from app.database.repositories.common.user_repository import RoleRepository, UserRepository
from app.database.session import dispose_engine, session_scope
from app.services.collection.contributor_service import hash_device_token
from app.services.collection.points_service import PointsService
from scripts.seed_missions import ensure_demo_missions, tone_wav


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


async def ensure_demo_collaborator() -> None:
    """Create the demo collaborator account (Collaborateur role) if its password is set and the account is absent."""
    email, password = settings.DEMO_COLLABORATOR_EMAIL.lower(), settings.DEMO_COLLABORATOR_PASSWORD
    if not email or not password:
        print("Compte collaborateur de démo ignoré : DEMO_COLLABORATOR_PASSWORD absent de .env.")
        return
    async with session_scope() as session:
        users = UserRepository(session)
        if await users.get_by_email(email) is not None:
            return
        role = await RoleRepository(session).get_by_name(RoleName.COLLABORATOR)
        if role is None:
            sys.exit("Rôles absents : lancer d'abord `uv run python scripts/init_db.py`.")
        await users.create(
            email=email,
            full_name="Aïssatou Bah (ONG Santé Guinée)",
            hashed_password=hash_password(password),
            role_id=role.id,
        )
        print(f"Compte collaborateur de démo créé : {email}")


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


MODERATION_FLAG_REASONS = (
    "Fort bruit de fond, à réécouter.",
    "La voix ne semble pas répondre à la mission.",
)


async def seed_moderation_cases() -> None:
    """Add cases that moderation must spot (idempotent).

    A suspicious account (12 voices on the same day, of the same length, 8 of them rejected), a pair of contributors
    who only say "yes" to each other's voices, and two voices flagged by an administrator.
    """
    now = utcnow()
    created = 0
    async with session_scope() as session:
        languages = [lang.code for lang in await LanguageRepository(session).list_ordered(active_only=True)]
        if not languages:
            return
        language = languages[0]
        prompt_id = (
            await session.execute(
                select(Prompt.id).where(Prompt.language_code == language, Prompt.status == ContentStatus.PUBLISHED)
            )
        ).scalar()

        async def ensure_person(kind: str, index: int) -> Contributor:
            person = await session.get(Contributor, _demo_id(kind, index))
            if person is None:
                joined = now - timedelta(days=DEMO_DAYS)
                person = Contributor(
                    id=_demo_id(kind, index),
                    token_hash=hash_device_token(f"demo-{kind}-device-{index}"),
                    language_code=language,
                    consent_method=ConsentMethod.BUTTON,
                    consent_version=settings.CONSENT_VERSION,
                    consent_given_at=joined,
                    last_seen_at=now,
                    created_at=joined,
                    age_range=AgeRange.A25_34,
                    gender=Gender.MALE,
                    region=Region.CONAKRY,
                )
                session.add(person)
                await session.flush()
            return person

        async def ensure_voice(
            author: Contributor,
            recording_id: str,
            at: datetime,
            status: RecordingStatus,
            duration_ms: int = 4000,
            **votes: int,
        ) -> bool:
            if await session.get(Recording, recording_id) is not None:
                return False
            upload = UploadFile(
                file=io.BytesIO(tone_wav(duration_ms / 1000, 440, 8000)), filename=f"{recording_id}.wav"
            )
            stored = await save_recording(upload, language, recording_id, at.strftime("%Y/%m"))
            session.add(
                Recording(
                    id=recording_id,
                    contributor_id=author.id,
                    prompt_id=prompt_id,
                    language_code=language,
                    status=status,
                    audio_path=stored.relative_path,
                    mime_type=stored.mime_type,
                    size_bytes=stored.size_bytes,
                    duration_ms=duration_ms,
                    checksum_sha256=stored.sha256,
                    recorded_at=at,
                    received_at=at,
                    speaker_age_range=author.age_range,
                    speaker_gender=author.gender,
                    speaker_region=author.region,
                    created_at=at,
                    updated_at=at,
                    **votes,
                )
            )
            await session.flush()
            return True

        # Suspicious account: a burst of identical voices, most of them rejected
        suspect = await ensure_person("suspect", 0)
        burst = now - timedelta(days=1)
        for i in range(12):
            rejected = i < 8
            created += await ensure_voice(
                suspect,
                _demo_id("suspect-recording", i),
                burst + timedelta(minutes=i),
                RecordingStatus.REJECTED if rejected else RecordingStatus.PENDING,
                votes_no=3 if rejected else 0,
            )

        # Cross validators: each one says "yes" to every voice of the other, and to nothing else
        pair = [await ensure_person("pair", 0), await ensure_person("pair", 1)]
        for side, author in enumerate(pair):
            listener = pair[1 - side]
            for i in range(6):
                recording_id = _demo_id(f"pair-recording-{side}", i)
                at = now - timedelta(days=2, hours=i)
                # Lengths differ so that the pair is not also listed as a suspicious account
                duration_ms = 3000 + i * 700
                if await ensure_voice(author, recording_id, at, RecordingStatus.PENDING, duration_ms, votes_yes=1):
                    created += 1
                    session.add(
                        Validation(
                            id=_demo_id(f"pair-vote-{side}", i),
                            recording_id=recording_id,
                            contributor_id=listener.id,
                            vote=Vote.YES,
                            created_at=at + timedelta(minutes=30),
                        )
                    )
                    await session.flush()

        # Two voices flagged by hand by an administrator
        admin = (await session.execute(select(User).order_by(User.created_at).limit(1))).scalar()
        candidates = (
            (
                await session.execute(
                    select(Recording.id)
                    .where(
                        Recording.id.in_([_demo_id("recording", n) for n in range(DEMO_RECORDINGS)]),
                        Recording.status == RecordingStatus.PENDING,
                        Recording.votes_no == 0,
                    )
                    .order_by(Recording.received_at.desc())
                    .limit(len(MODERATION_FLAG_REASONS))
                )
            )
            .scalars()
            .all()
        )
        for index, (recording_id, reason) in enumerate(zip(candidates, MODERATION_FLAG_REASONS, strict=False)):
            flag_id = _demo_id("flag", index)
            if await session.get(RecordingFlag, flag_id) is not None:
                continue
            session.add(
                RecordingFlag(
                    id=flag_id,
                    recording_id=recording_id,
                    source=FlagReason.MANUAL,
                    reason=reason,
                    status=FlagStatus.OPEN,
                    created_by_id=admin.id if admin else None,
                    created_by_name=admin.full_name if admin else None,
                    created_at=now,
                )
            )
            created += 1
        await session.flush()
    print(f"Cas de modération de démonstration : {created} élément(s) créé(s)")


# (title, kind, operator, cost in points, displayed value, stock or None for unlimited, active)
REWARD_OFFERS = (
    ("Crédit Cellcom 2 000 GNF", RewardKind.AIRTIME, MobileOperator.CELLCOM, 30, "2 000 GNF", None, True),
    ("Data Orange 500 Mo", RewardKind.DATA, MobileOperator.ORANGE, 50, "500 Mo pendant 3 jours", 40, True),
    ("Crédit Orange 5 000 GNF", RewardKind.AIRTIME, MobileOperator.ORANGE, 80, "5 000 GNF", None, True),
    ("Data MTN 1 Go", RewardKind.DATA, MobileOperator.MTN, 120, "1 Go pendant 7 jours", 25, True),
    ("Crédit MTN 10 000 GNF", RewardKind.AIRTIME, MobileOperator.MTN, 200, "10 000 GNF", 10, False),
)
# Status of the demo exchange requests, made by the Challenger accounts 1 to 6 (account 0 is left untouched)
REDEMPTION_STATUSES = (
    RedemptionStatus.SERVED,
    RedemptionStatus.SERVED,
    RedemptionStatus.PENDING,
    RedemptionStatus.PENDING,
    RedemptionStatus.REFUSED,
    RedemptionStatus.REFUSED,
)
REFUSAL_NOTE = "Numéro injoignable, demande annulée."


async def seed_rewards() -> None:
    """Add reward offers and a few exchange requests in each status (idempotent).

    Each request debits points like a real one (the cheapest offers that the account can afford); a refused one has
    its points given back.
    """
    now = utcnow()
    created = 0
    async with session_scope() as session:
        offers = []
        for index, (title, kind, operator, cost, value, stock, active) in enumerate(REWARD_OFFERS):
            offer = await session.get(RewardOffer, _demo_id("reward-offer", index))
            if offer is None:
                offer = RewardOffer(
                    id=_demo_id("reward-offer", index),
                    title=title,
                    kind=kind,
                    operator=operator,
                    cost_points=cost,
                    display_value=value,
                    stock=stock,
                    is_active=active,
                    sort_order=index + 1,
                )
                session.add(offer)
                await session.flush()
                created += 1
            offers.append(offer)

        admin = (await session.execute(select(User).order_by(User.created_at).limit(1))).scalar()
        points = PointsService(session)
        affordable = sorted((o for o in offers if o.is_active), key=lambda o: o.cost_points)[:2]
        for index, status in enumerate(REDEMPTION_STATUSES):
            redemption_id = _demo_id("redemption", index)
            if await session.get(Redemption, redemption_id) is not None:
                continue
            person = await session.get(Contributor, _demo_id("contributor", (index + 1) * 4))
            if person is None or person.account_id is None:
                continue
            balance = await points.account_total(person.account_id)
            fitting = [o for o in reversed(affordable) if o.cost_points <= balance]
            if not fitting:
                continue
            offer = fitting[0]
            at = now - timedelta(days=len(REDEMPTION_STATUSES) - index, hours=3)
            redemption = Redemption(
                id=redemption_id,
                contributor_id=person.id,
                account_id=person.account_id,
                offer_id=offer.id,
                offer_title=offer.title,
                display_value=offer.display_value,
                points=offer.cost_points,
                status=status,
                created_at=at,
                updated_at=at,
            )
            if status != RedemptionStatus.PENDING:
                redemption.decided_at = at + timedelta(hours=5)
                redemption.decided_by_id = admin.id if admin else None
                redemption.decided_by_name = admin.full_name if admin else None
                redemption.decision_note = REFUSAL_NOTE if status == RedemptionStatus.REFUSED else None
            session.add(redemption)
            await session.flush()
            await points.debit_for(redemption)
            if status == RedemptionStatus.REFUSED:
                await points.refund_for(redemption)
            elif offer.stock is not None:
                offer.stock -= 1
            created += 1
        await session.flush()
    print(f"Récompenses de démonstration : {created} élément(s) créé(s)")


# (title, organization, language, theme, goal in validated hours, budget in GNF, start and end in days from today,
# status, link the published missions of the language)
CAMPAIGNS = (
    (
        "50 heures de soussou sur la santé",
        "ONG Santé Guinée",
        "sus",
        "sante",
        50,
        25_000_000,
        (-30, 60),
        CampaignStatus.ACTIVE,
        True,
    ),
    (
        "2 heures de pular sur le marché",
        "ONG Santé Guinée",
        "fuf",
        "commerce",
        2,
        1_500_000,
        (-20, 40),
        CampaignStatus.SUBMITTED,
        True,
    ),
    (
        "20 heures de malinké sur l'agriculture",
        "ONG Santé Guinée",
        "emk",
        "agriculture",
        20,
        10_000_000,
        (7, 120),
        CampaignStatus.DRAFT,
        False,
    ),
)


async def seed_campaigns() -> None:
    """Add the demo campaigns of the demo collaborator, and link missions to the first two (idempotent).

    A linked campaign counts the voices of its missions; the demo missions have no health or market theme, so the
    first two campaigns get the published missions of their language to show some progress.
    """
    created = 0
    today = utcnow().date()
    async with session_scope() as session:
        owner = await UserRepository(session).get_by_email(settings.DEMO_COLLABORATOR_EMAIL.lower())
        if owner is None:
            print("Campagnes de démonstration ignorées : pas de compte collaborateur de démo.")
            return
        active = {lang.code for lang in await LanguageRepository(session).list_ordered(active_only=True)}
        for index, (title, organization, language, theme, hours, budget, days, status, link) in enumerate(CAMPAIGNS):
            if language not in active:
                continue
            campaign_id = _demo_id("campaign", index)
            if await session.get(Campaign, campaign_id) is None:
                session.add(
                    Campaign(
                        id=campaign_id,
                        organization=organization,
                        title=title,
                        language_code=language,
                        theme=theme,
                        target_hours=hours,
                        budget_gnf=budget,
                        starts_on=today + timedelta(days=days[0]),
                        ends_on=today + timedelta(days=days[1]),
                        status=status,
                        created_by_id=owner.id,
                        created_by_name=owner.full_name,
                    )
                )
                await session.flush()
                created += 1
            if link:
                missions = (
                    await session.execute(
                        select(Prompt).where(
                            Prompt.language_code == language,
                            Prompt.status == ContentStatus.PUBLISHED,
                            Prompt.campaign_id.is_(None),
                        )
                    )
                ).scalars()
                for mission in missions:
                    mission.campaign_id = campaign_id
        await session.flush()
    print(f"Campagnes de démonstration : {created} créée(s)")


def _demo_id(kind: str, index: int) -> str:
    """Deterministic identifier of a demo row, so a rerun finds what it already created."""
    return str(uuid.uuid5(DEMO_NAMESPACE, f"{kind}-{index}"))


async def main() -> None:
    """Crée le compte de démo et, par langue, les consignes de démo manquantes (repérées par langue et thème)."""
    if settings.is_production:
        sys.exit("Données de démonstration interdites en production.")
    await ensure_demo_account()
    await ensure_demo_collaborator()
    await ensure_demo_missions(refresh_existing=True)
    await seed_demo_voices()
    await seed_moderation_cases()
    await seed_rewards()
    await seed_campaigns()
    await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
