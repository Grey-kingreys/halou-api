"""Ce fichier sert à définir les schémas du mode Challenger : demande et confirmation du code, points."""

from typing import Self

from pydantic import EmailStr, Field, model_validator

from app.core.constants import AgeRange, Gender, Region, VerificationChannel
from app.schemas.collection.contributor import ContributorOut
from app.schemas.common.base import InputModel, ORMModel


class ChallengerTargetIn(InputModel):
    """Numéro de téléphone ou adresse email du compte : l'un ou l'autre, jamais les deux."""

    phone: str | None = Field(
        default=None,
        max_length=32,
        examples=["620 00 00 00"],
        description="Numéro guinéen (9 chiffres) ou international (+224...).",
    )
    email: EmailStr | None = Field(default=None, max_length=254, examples=["amadou@kumakaan.gn"])

    @model_validator(mode="after")
    def _exactly_one(self) -> Self:
        if bool(self.phone) == bool(self.email):
            raise ValueError("Donnez un numéro de téléphone ou une adresse email, pas les deux.")
        return self


class ChallengerConfirmIn(ChallengerTargetIn):
    """Cible (la même que pour la demande) et code reçu."""

    code: str = Field(pattern=r"^\d{6}$", examples=["123456"], description="Les 6 chiffres reçus.")


class ChallengerProfileIn(InputModel):
    """Profil complet d'un compte Challenger : nom, tranche d'âge, genre et région."""

    name: str = Field(min_length=1, max_length=80, examples=["Mariama Diallo"])
    age_range: AgeRange
    gender: Gender
    region: Region


class CodeRequestOut(ORMModel):
    """Réponse à la demande de code."""

    channel: VerificationChannel
    target_masked: str = Field(description="Cible masquée, à répéter à la personne (+224*******12, j***@kumakaan.gn).")
    expires_in_seconds: int
    dev_code: str | None = Field(
        default=None, description="Code en clair, uniquement pour un SMS avec ENVIRONMENT=development (tests)."
    )


class ChallengerOut(ORMModel):
    """Résultat de la confirmation : le profil, désormais en mode Challenger."""

    contributor: ContributorOut
    joined_existing_account: bool = Field(
        description="Vrai si ce téléphone a rejoint un compte qui existait déjà (ses points s'ajoutent à ceux du compte)."
    )
    profile_complete: bool = Field(
        description="Vrai si le compte a déjà son nom, sa tranche d'âge, son genre et sa région (inutile de les redemander)."
    )


class PointsOut(ORMModel):
    """Points et série de jours, à annoncer à voix haute."""

    confirmed_points: int = Field(description="Points validés d'un Challenger (tous les téléphones de son compte).")
    pending_points: int = Field(description="Points d'un téléphone sans compte : confirmés dès qu'il passe Challenger.")
    streak_days: int = Field(description="Jours consécutifs avec au moins une contribution (voix envoyée ou avis).")
    streak_bonus_points: int = Field(description="Bonus de la série, à afficher à part : il n'est pas dans le total.")
    contributed_today: bool
