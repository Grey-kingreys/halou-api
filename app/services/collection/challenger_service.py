"""Ce fichier sert au mode Challenger : compte par téléphone ou e-mail, code de confirmation, fusion (API-09, API-10).

Le compte se crée **sur le téléphone déjà utilisé** : la personne garde son identité anonyme, ses voix et ses
points en attente. Si le numéro (ou l'adresse) appartient déjà à un compte ouvert sur un autre téléphone, ce
téléphone est rattaché au compte : ses voix, ses votes, ses réservations et ses points y passent (API-10).
"""

import hashlib
import hmac
import re
import secrets
from datetime import timedelta

from sqlalchemy import delete, exists, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.core.config import settings
from app.core.constants import AccountResult, CodeChannel, ContributorMode, RewardKind, Vote
from app.core.exceptions import ConflictError, NotFoundError, RateLimitError, ValidationError
from app.database.base import as_utc, utcnow
from app.database.models.collection.assignment import Assignment
from app.database.models.collection.contributor import Contributor
from app.database.models.collection.recording import Recording, Validation
from app.database.models.collection.reward import RewardEvent, VerificationCode
from app.database.repositories.collection.reward_repository import VerificationCodeRepository
from app.integrations.messaging import mask, send_code


_GUINEA_MOBILE = re.compile(r"^6\d{8}$")
_E164 = re.compile(r"^\+[1-9]\d{7,14}$")


def normalize_phone(value: str) -> str:
    """Normalise un numéro au format E.164 compact.

    Les mobiles guinéens (avec ou sans +224 / 00224, espaces, points, tirets) deviennent « +2246XXXXXXXX ».

    Args:
        value: numéro tapé sur le gros clavier.

    Returns:
        Le numéro normalisé.

    Raises:
        ValidationError: numéro inexploitable.
    """
    compact = re.sub(r"[\s.\-()/]", "", value)
    if compact.startswith("00"):
        compact = "+" + compact[2:]
    local = compact.removeprefix("+224")
    if _GUINEA_MOBILE.match(local) and (compact.startswith("+224") or not compact.startswith("+")):
        return f"+224{local}"
    if _E164.match(compact) and not compact.startswith("+224"):
        return compact
    raise ValidationError(
        "Numéro invalide : 9 chiffres commençant par 6 (ex. 620 12 34 56), ou numéro international avec indicatif.",
        details={"field": "phone"},
    )


def _code_hash(challenge_id: str, code: str) -> str:
    return hmac.new(settings.SECRET_KEY.encode(), f"{challenge_id}:{code}".encode(), hashlib.sha256).hexdigest()


class ChallengerService:
    """Règles du compte Challenger."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service avec la session de la requête."""
        self.session = session
        self.codes = VerificationCodeRepository(session)

    async def send(self, device: Contributor, *, phone: str | None, email: str | None) -> dict:
        """Envoie un code à 6 chiffres (SMS simulé en démo) et renvoie de quoi afficher l'écran du code."""
        if bool(phone) == bool(email):
            raise ValidationError("Donnez un numéro de téléphone ou une adresse e-mail.", details={"field": "phone"})
        channel = CodeChannel.SMS if phone else CodeChannel.EMAIL
        destination = normalize_phone(phone) if phone else email.strip().lower()  # type: ignore[union-attr]
        if device.mode == ContributorMode.CHALLENGER and destination not in (device.phone, device.email):
            raise ConflictError("Ce téléphone est déjà rattaché à un compte Challenger.")
        since = utcnow() - timedelta(hours=1)
        if (
            await self.codes.count_since(since=since, contributor_id=device.id) >= settings.CODE_SENDS_PER_HOUR
            or await self.codes.count_since(since=since, destination=destination) >= settings.CODE_SENDS_PER_HOUR
        ):
            raise RateLimitError("Trop de codes demandés : réessayez dans une heure.")
        code = f"{secrets.randbelow(10**6):06d}"
        challenge = VerificationCode(
            contributor_id=device.id,
            channel=channel,
            destination=destination,
            code_hash="",
            expires_at=utcnow() + timedelta(minutes=settings.CODE_TTL_MINUTES),
        )
        self.session.add(challenge)
        await self.session.flush()
        challenge.code_hash = _code_hash(challenge.id, code)
        simulated = await send_code(channel, destination, code)
        return {
            "challenge_id": challenge.id,
            "channel": channel,
            "destination": mask(channel, destination),
            "expires_in": settings.CODE_TTL_MINUTES * 60,
            "dev_code": code if simulated and not settings.is_production else None,
        }

    async def check(
        self, device: Contributor, challenge_id: str, code: str
    ) -> tuple[VerificationCode | None, str | None]:
        """Vérifie un code. Un essai raté est compté **et enregistré** : la route ne lève pas d'exception.

        Returns:
            (code validé, None) ou (None, code d'erreur stable).
        """
        challenge = await self.codes.get(challenge_id)
        if challenge is None or challenge.contributor_id != device.id:
            raise NotFoundError("Code introuvable : demandez-en un nouveau.")
        if challenge.consumed_at is not None:
            return None, "code_deja_utilise"
        if as_utc(challenge.expires_at) < utcnow():
            return None, "code_expire"
        if challenge.attempts >= settings.CODE_MAX_ATTEMPTS:
            return None, "trop_d_essais"
        challenge.attempts += 1
        if not hmac.compare_digest(challenge.code_hash, _code_hash(challenge.id, code.strip())):
            return None, "code_invalide"
        challenge.consumed_at = utcnow()
        return challenge, None

    async def open_account(self, device: Contributor, challenge: VerificationCode) -> tuple[Contributor, str, dict]:
        """Crée le compte sur ce téléphone, ou rattache ce téléphone au compte existant (API-10).

        Returns:
            (compte, résultat, compteurs de la fusion).
        """
        field = Contributor.phone if challenge.channel == CodeChannel.SMS else Contributor.email
        account = (
            await self.session.execute(select(Contributor).where(field == challenge.destination))
        ).scalar_one_or_none()
        if account is not None and not account.is_active:
            account = None  # compte fermé (consentement retiré) : on repart de ce téléphone
        if account is None or account.id == device.id:
            if device.mode == ContributorMode.CHALLENGER and account is not None:
                return device, AccountResult.ALREADY, {}
            device.mode = ContributorMode.CHALLENGER
            setattr(device, "phone" if challenge.channel == CodeChannel.SMS else "email", challenge.destination)
            device.account_verified_at = utcnow()
            await self.session.flush()
            return device, AccountResult.CREATED, {}
        moved = await self.merge(device, account)
        return account, AccountResult.MERGED, moved

    async def merge(self, source: Contributor, target: Contributor) -> dict:
        """Rattache tout ce que `source` a fait sans compte au compte `target`.

        Garde-fous : un vote qui deviendrait un vote sur sa propre voix, ou un second vote sur la même voix,
        est retiré (et ses points avec) ; une mission réservée des deux côtés n'est gardée qu'une fois.
        Les voix déjà jugées gardent leur statut.
        """
        s = self.session
        target_recordings = select(Recording.id).where(Recording.contributor_id == target.id)
        source_recordings = select(Recording.id).where(Recording.contributor_id == source.id)
        target_voted = select(Validation.recording_id).where(Validation.contributor_id == target.id)
        dropped = (
            (
                await s.execute(
                    select(Validation).where(
                        (Validation.contributor_id == source.id)
                        & (Validation.recording_id.in_(target_recordings) | Validation.recording_id.in_(target_voted))
                    )
                )
            )
            .scalars()
            .all()
        )
        dropped += (
            (
                await s.execute(
                    select(Validation).where(
                        Validation.contributor_id == target.id, Validation.recording_id.in_(source_recordings)
                    )
                )
            )
            .scalars()
            .all()
        )
        for validation in dropped:
            recording = await s.get(Recording, validation.recording_id)
            if recording is not None:
                if validation.vote == Vote.YES:
                    recording.votes_yes = max(0, recording.votes_yes - 1)
                else:
                    recording.votes_no = max(0, recording.votes_no - 1)
            await s.execute(
                delete(RewardEvent).where(
                    RewardEvent.recording_id == validation.recording_id,
                    RewardEvent.contributor_id == validation.contributor_id,
                    RewardEvent.kind == RewardKind.VALIDATION,
                )
            )
            await s.delete(validation)
        await s.flush()

        recordings = (
            await s.execute(
                update(Recording).where(Recording.contributor_id == source.id).values(contributor_id=target.id)
            )
        ).rowcount
        validations = (
            await s.execute(
                update(Validation).where(Validation.contributor_id == source.id).values(contributor_id=target.id)
            )
        ).rowcount
        points = int(
            (
                await s.execute(
                    select(func.coalesce(func.sum(RewardEvent.points), 0)).where(
                        RewardEvent.contributor_id == source.id
                    )
                )
            ).scalar_one()
        )
        await s.execute(
            update(RewardEvent).where(RewardEvent.contributor_id == source.id).values(contributor_id=target.id)
        )
        held = aliased(Assignment)
        duplicate = exists().where(
            held.contributor_id == target.id,
            held.prompt_id == Assignment.prompt_id,
            held.language_code == Assignment.language_code,
        )
        await s.execute(delete(Assignment).where(Assignment.contributor_id == source.id, duplicate))
        await s.execute(
            update(Assignment).where(Assignment.contributor_id == source.id).values(contributor_id=target.id)
        )
        source.merged_into_id = target.id
        await s.flush()
        return {"recordings": recordings, "validations": validations, "points": points}
