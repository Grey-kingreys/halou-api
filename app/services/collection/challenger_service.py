"""Ce fichier sert à passer un téléphone en mode Challenger : code de confirmation, compte, rattachement.

Parcours : le téléphone demande un code pour un numéro ou une email, puis le confirme.
- Le code a 6 chiffres, vit `CHALLENGER_CODE_TTL_MINUTES` minutes, accepte `CHALLENGER_CODE_MAX_ATTEMPTS` essais
  faux, et n'est gardé que sous forme d'empreinte HMAC.
- Par email, le code part par SMTP (Mailpit en développement). Par SMS, il est simulé : journalisé côté serveur
  et, uniquement avec ENVIRONMENT=development, renvoyé dans la réponse. En production, le SMS est refusé tant
  qu'aucun fournisseur n'est branché.

Rattachement (règle choisie) : un numéro ou une email n'appartient qu'à un seul compte.
- Cible inconnue : le compte du téléphone est créé (ou complété s'il en a déjà un sans cette sorte de contact).
- Cible déjà liée à un compte et téléphone sans compte : le téléphone rejoint ce compte. Rien n'est perdu : les
  enregistrements, avis et points de chaque téléphone restent à leur auteur, et le compte les additionne.
- Téléphone déjà dans un autre compte, ou déjà muni d'un autre numéro (ou d'une autre email) : refusé (409).
  Fusionner deux comptes ou changer de numéro n'est pas géré.
"""

import hashlib
import hmac
import secrets
from datetime import timedelta

from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.constants import VerificationChannel
from app.core.contact import mask_email, mask_phone, normalize_email, normalize_phone
from app.core.exceptions import (
    AccountRequiredError,
    ConflictError,
    ExpiredCodeError,
    IntegrationError,
    InvalidCodeError,
    RateLimitError,
    TooManyAttemptsError,
)
from app.core.logging import get_logger
from app.core.mailer import send_email
from app.database.base import as_utc, new_id, utcnow
from app.database.models.collection.account import Account
from app.database.models.collection.contributor import Contributor
from app.database.repositories.collection.account_repository import AccountRepository, VerificationCodeRepository
from app.schemas.collection.challenger import ChallengerProfileIn


logger = get_logger(__name__)


def _hash_code(code_id: str, target: str, code: str) -> str:
    """Empreinte HMAC-SHA256 du code, liée à son identifiant et à sa cible (la clé secrète du serveur la protège)."""
    return hmac.new(settings.SECRET_KEY.encode(), f"{code_id}:{target}:{code}".encode(), hashlib.sha256).hexdigest()


class ChallengerService:
    """Règles du mode Challenger."""

    def __init__(self, session: AsyncSession) -> None:
        """Initialise le service avec la session de la requête."""
        self.session = session
        self.accounts = AccountRepository(session)
        self.codes = VerificationCodeRepository(session)

    @staticmethod
    def normalize(phone: str | None, email: str | None) -> tuple[VerificationChannel, str]:
        """Canal et cible normalisée d'une demande (un numéro ou une email, jamais les deux)."""
        if phone:
            return VerificationChannel.SMS, normalize_phone(phone)
        return VerificationChannel.EMAIL, normalize_email(email or "")

    async def request_code(self, contributor: Contributor, channel: VerificationChannel, target: str) -> dict:
        """Crée un code, invalide les précédents de ce téléphone pour cette cible et l'envoie.

        Returns:
            channel, target_masked, expires_in_seconds, dev_code (SMS en développement seulement).

        Raises:
            RateLimitError: trop de codes déjà demandés pour cette cible.
            IntegrationError: email impossible à envoyer, ou SMS en production.
        """
        if channel == VerificationChannel.SMS and settings.is_production:
            raise IntegrationError("L'envoi de SMS n'est pas encore disponible. Utilisez une adresse email.")
        now = utcnow()
        recent = await self.codes.count_since(target, now - timedelta(hours=1))
        if recent >= settings.CHALLENGER_CODES_PER_TARGET_PER_HOUR:
            raise RateLimitError("Trop de codes demandés pour ce contact. Réessayez dans une heure.")
        previous = await self.codes.latest_open(contributor.id, channel, target)
        if previous is not None:
            previous.consumed_at = now  # un seul code valable à la fois

        code = f"{secrets.randbelow(10**6):06d}"
        code_id = new_id()
        await self.codes.create(
            id=code_id,
            contributor_id=contributor.id,
            channel=channel,
            target=target,
            code_hash=_hash_code(code_id, target, code),
            expires_at=now + timedelta(minutes=settings.CHALLENGER_CODE_TTL_MINUTES),
            created_at=now,
        )
        minutes = settings.CHALLENGER_CODE_TTL_MINUTES
        dev_code = None
        if channel == VerificationChannel.EMAIL:
            await send_email(
                target,
                f"Votre code Koumakaan : {code}",
                f"Votre code de confirmation Koumakaan est {code}.\n"
                f"Il est valable {minutes} minutes. Si vous n'avez rien demandé, ignorez ce message.\n",
            )
            masked = mask_email(target)
        else:
            logger.info("sms_simule", target=mask_phone(target))
            if settings.ENVIRONMENT == "development":
                dev_code = code
            masked = mask_phone(target)
        return {
            "channel": channel,
            "target_masked": masked,
            "expires_in_seconds": minutes * 60,
            "dev_code": dev_code,
        }

    async def confirm(
        self, contributor: Contributor, channel: VerificationChannel, target: str, code: str
    ) -> tuple[Contributor, bool]:
        """Vérifie le code puis rattache le téléphone à un compte Challenger.

        Returns:
            (contributeur à jour, vrai si le téléphone a rejoint un compte qui existait déjà).

        Raises:
            InvalidCodeError: aucun code en cours pour cette cible, ou code faux.
            ExpiredCodeError: code périmé.
            TooManyAttemptsError: trop d'essais faux sur ce code.
            ConflictError: le téléphone ou la cible appartient déjà à un autre compte.
        """
        entry = await self.codes.latest_open(contributor.id, channel, target)
        if entry is None:
            raise InvalidCodeError()
        if as_utc(entry.expires_at) < utcnow():  # type: ignore[operator]
            raise ExpiredCodeError()
        if entry.attempts >= settings.CHALLENGER_CODE_MAX_ATTEMPTS:
            raise TooManyAttemptsError()
        if not hmac.compare_digest(entry.code_hash, _hash_code(entry.id, target, code)):
            entry.attempts += 1
            # La session est annulée quand une erreur remonte : on valide le compteur d'essais avant de refuser.
            await self.session.commit()
            raise InvalidCodeError(
                details={"remainingAttempts": max(settings.CHALLENGER_CODE_MAX_ATTEMPTS - entry.attempts, 0)}
            )
        entry.consumed_at = utcnow()
        joined = await self._attach(contributor, channel, target)
        return contributor, joined

    async def _attach(self, contributor: Contributor, channel: VerificationChannel, target: str) -> bool:
        field = "phone" if channel == VerificationChannel.SMS else "email"
        existing = await self.accounts.get_by_target(channel, target)
        current = contributor.account
        if existing is not None and current is not None and existing.id != current.id:
            raise ConflictError("Ce contact appartient déjà à un autre compte.", details={"field": field})
        if existing is not None:
            joined = current is None
            contributor.account_id = existing.id
            contributor.account = existing
            self._copy_demographics(existing, contributor)
            await self.session.flush()
            return joined
        if current is not None:
            if getattr(current, field) not in (None, target):
                raise ConflictError(
                    "Ce téléphone a déjà un compte avec un autre contact : changer de contact n'est pas possible.",
                    details={"field": field},
                )
            setattr(current, field, target)
            await self.session.flush()
            return False
        try:
            async with self.session.begin_nested():
                account = await self.accounts.create(**{field: target})
        except IntegrityError:  # deux confirmations simultanées pour la même cible : on rejoint le compte gagnant
            account = await self.accounts.get_by_target(channel, target)
            if account is None:
                raise
            contributor.account_id = account.id
            contributor.account = account
            self._copy_demographics(account, contributor)
            await self.session.flush()
            return True
        contributor.account_id = account.id
        contributor.account = account
        await self.session.flush()
        return False

    @staticmethod
    def _copy_demographics(account: Account, contributor: Contributor) -> None:
        """Le téléphone qui rejoint un compte prend son âge, son genre et sa région (quand le compte les a)."""
        for field in ("age_range", "gender", "region"):
            value = getattr(account, field)
            if value:
                setattr(contributor, field, value)

    async def save_profile(self, contributor: Contributor, payload: ChallengerProfileIn) -> Contributor:
        """Enregistre le profil sur le compte et copie âge, genre et région sur ce téléphone.

        Les enregistrements gardent ainsi leurs données démographiques.
        """
        account = contributor.account
        if account is None:  # garde-fou : la dépendance CurrentChallengerContributor l'exclut déjà
            raise AccountRequiredError()
        account.display_name = payload.name
        for field in ("age_range", "gender", "region"):
            value = str(getattr(payload, field))
            setattr(account, field, value)
            setattr(contributor, field, value)
        await self.session.flush()
        return contributor

    async def detach_on_withdrawal(self, contributor: Contributor) -> None:
        """Retrait du consentement : codes effacés, téléphone détaché, compte supprimé s'il n'a plus de téléphone."""
        await self.codes.delete_for_contributor(contributor.id)
        account = contributor.account
        if account is None:
            return
        contributor.account_id = None
        contributor.account = None
        await self.session.flush()
        if not await self.accounts.contributor_ids(account.id):
            await self.accounts.delete(account)
