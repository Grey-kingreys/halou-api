"""Ce fichier sert à définir les schémas du mode Challenger (compte, code, points, série)."""

from datetime import datetime

from pydantic import EmailStr, Field

from app.core.constants import AccountResult, CodeChannel, ContributorMode, RewardKind, RewardStatus
from app.schemas.collection.contributor import ContributorOut
from app.schemas.common.base import InputModel, ORMModel


class CodeRequest(InputModel):
    """Numéro tapé sur le gros clavier (par défaut) ou adresse e-mail (CHA-02)."""

    phone: str | None = Field(default=None, max_length=24, examples=["620 12 34 56"])
    email: EmailStr | None = None


class CodeSent(ORMModel):
    """Code envoyé : l'écran suivant demande les 6 chiffres."""

    challenge_id: str
    channel: CodeChannel
    destination: str = Field(description="Destinataire masqué, à afficher en petit.")
    expires_in: int = Field(description="Validité du code, en secondes.")
    dev_code: str | None = Field(default=None, description="Démo uniquement (SMS simulé) : jamais en production.")


class CodeVerify(InputModel):
    """Code reçu, tapé sur le gros clavier."""

    challenge_id: str = Field(max_length=36)
    code: str = Field(pattern=r"^\d{6}$", description="6 chiffres.")


class MergeCounts(ORMModel):
    """Ce qui a été rattaché au compte (API-10)."""

    recordings: int = 0
    validations: int = 0
    points: int = 0


class AccountOut(ORMModel):
    """Compte Challenger ouvert, ou téléphone rattaché à un compte existant."""

    result: AccountResult
    contributor: ContributorOut
    merged: MergeCounts | None = None


class RewardEventOut(ORMModel):
    """Mouvement de points."""

    kind: RewardKind
    points: int
    status: RewardStatus
    recording_id: str
    created_at: datetime
    decided_at: datetime | None


class RewardsOut(ORMModel):
    """Points et série, annoncés à la voix (CHA-05 à CHA-07)."""

    mode: ContributorMode
    points_confirmed: int
    points_pending: int = Field(description="Attendent que les voix soient jugées (CHA-07).")
    streak_days: int = Field(description="Jours consécutifs avec au moins une voix (série en cours).")
    spoke_today: bool
    next_streak_bonus: int = Field(description="Points de série du prochain jour (aujourd'hui s'il n'a pas parlé).")
    events: list[RewardEventOut]
