"""Ce fichier sert à définir les schémas des contributeurs (inscription par icônes, profil, statistiques)."""

from datetime import datetime

from pydantic import Field

from app.core.constants import AgeRange, ConsentMethod, ContributorMode, Gender, Region, SyncResult
from app.schemas.common.base import InputModel, ORMModel


class ConsentIn(InputModel):
    """Consentement donné après écoute de l'explication vocale."""

    accepted: bool = Field(description="Doit valoir true : sans consentement, aucune voix n'est collectée.")
    method: ConsentMethod
    version: str = Field(max_length=16, description="Version de l'explication écoutée (voir le paquet de langue).")
    given_at: datetime | None = Field(
        default=None, description="Heure du téléphone au moment du « oui » (le consentement est donné hors connexion)."
    )


class ContributorRegister(InputModel):
    """Identité anonyme créée **sur le téléphone, sans réseau** (SIM-04), puis envoyée à la synchronisation.

    Le téléphone tire lui-même `id` (UUID) et `deviceSecret` (32 octets aléatoires, encodés), les garde dans
    IndexedDB et envoie `deviceSecret` dans l'en-tête `X-Device-Token`. Le serveur n'en garde que l'empreinte.
    Renvoyer la même inscription ne crée rien de plus (200 `deja_recu`).
    """

    id: str = Field(pattern=r"^[0-9a-fA-F-]{36}$", description="UUID créé par le téléphone.")
    device_secret: str = Field(
        min_length=32, max_length=128, pattern=r"^[A-Za-z0-9_\-]+$", description="Secret aléatoire du téléphone."
    )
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
    mode: ContributorMode = Field(description="simple (sans compte) ou challenger.")
    account: str | None = Field(default=None, description="Numéro ou e-mail du compte Challenger, masqué.")
    language_code: str
    age_range: AgeRange | None
    gender: Gender | None
    region: Region | None
    dialect: str | None
    consent_method: ConsentMethod
    consent_version: str
    consent_given_at: datetime
    has_consent_audio: bool = False
    created_at: datetime


class ContributorAdminOut(ContributorOut):
    """Contributeur vu par le back-office."""

    is_active: bool
    withdrawn_at: datetime | None
    last_seen_at: datetime | None
    app_version: str | None
    recordings_count: int = 0


class RegistrationOut(ORMModel):
    """Accusé de l'inscription : `accepte` (nouvelle) ou `deja_recu` (renvoi)."""

    result: SyncResult
    contributor: ContributorOut


class ContributorStatsOut(ORMModel):
    """Compteurs annoncés à voix haute (« Vous avez donné 12 phrases, merci »)."""

    recordings: int
    recordings_validated: int
    recordings_pending: int
    minutes_recorded: float
    validations_given: int
