"""Ce fichier sert à définir les schémas des contributeurs (inscription par icônes, profil, statistiques)."""

from datetime import datetime

from pydantic import Field

from app.core.constants import AgeRange, ConsentMethod, ContributorMode, Gender, Region
from app.schemas.common.base import InputModel, ORMModel


class ConsentIn(InputModel):
    """Consentement donné après écoute de l'explication vocale."""

    accepted: bool = Field(description="Doit valoir true : sans consentement, aucune voix n'est collectée.")
    method: ConsentMethod
    version: str = Field(max_length=16, description="Version de l'explication écoutée (voir le paquet de langue).")


class ContributorRegister(InputModel):
    """Première ouverture de l'application. Seuls la langue et le consentement sont obligatoires."""

    language_code: str = Field(max_length=8, examples=["fuf"])
    consent: ConsentIn
    age_range: AgeRange | None = None
    gender: Gender | None = None
    region: Region | None = None
    dialect: str | None = Field(default=None, max_length=80)
    app_version: str | None = Field(default=None, max_length=32)


class ContributorUpdate(InputModel):
    """Modification du profil (par icônes)."""

    not_nullable = frozenset({"language_code"})

    language_code: str | None = Field(default=None, max_length=8)
    age_range: AgeRange | None = None
    gender: Gender | None = None
    region: Region | None = None
    dialect: str | None = Field(default=None, max_length=80)
    app_version: str | None = Field(default=None, max_length=32)


class ContributorOut(ORMModel):
    """Profil pseudonyme du contributeur."""

    id: str
    language_code: str
    age_range: AgeRange | None
    gender: Gender | None
    region: Region | None
    dialect: str | None
    consent_method: ConsentMethod
    consent_version: str
    consent_given_at: datetime
    has_consent_audio: bool = False
    mode: ContributorMode = ContributorMode.SIMPLE
    name: str | None = Field(default=None, description="Nom donné au compte Challenger, pour saluer la personne.")
    profile_complete: bool = Field(
        default=False, description="Vrai quand le compte a son nom, sa tranche d'âge, son genre et sa région."
    )
    phone_masked: str | None = Field(default=None, description="Numéro du compte Challenger, masqué.")
    email_masked: str | None = Field(default=None, description="Email du compte Challenger, masquée.")
    created_at: datetime


class ContributorAdminOut(ContributorOut):
    """Contributeur vu par le back-office."""

    is_active: bool
    withdrawn_at: datetime | None
    last_seen_at: datetime | None
    app_version: str | None
    recordings_count: int = 0


class RegistrationOut(ORMModel):
    """Réponse à l'inscription : le jeton n'est donné qu'une fois, le téléphone le garde."""

    contributor: ContributorOut
    device_token: str = Field(description="À envoyer dans l'en-tête X-Device-Token de chaque requête.")


class ContributorStatsOut(ORMModel):
    """Compteurs annoncés à voix haute (« Vous avez donné 12 phrases, merci »)."""

    recordings: int
    recordings_validated: int
    recordings_pending: int
    minutes_recorded: float
    validations_given: int
