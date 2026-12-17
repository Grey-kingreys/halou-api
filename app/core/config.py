"""Ce fichier sert à lire, valider et exposer la configuration de l'application (variables d'environnement)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, computed_field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


_DEV_SECRET = "dev-secret-key-change-me-dev-secret-key-change-me"


class Settings(BaseSettings):
    """Paramètres de la plateforme lus depuis l'environnement (et le fichier .env), regroupés par domaine."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Application -------------------------------------------------------
    APP_NAME: str = "Koumakaan API"
    ENVIRONMENT: Literal["development", "staging", "production", "test"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    TIMEZONE: str = "Africa/Conakry"
    PUBLIC_SITE_URL: str = "http://localhost:5173"
    ADMIN_WEB_URL: str = (
        "http://localhost:4101"  # adresse publique du back-office web (liens des emails), sans « / » final
    )
    CORS_ORIGINS: list[str] = ["http://localhost:4101", "http://localhost:4102"]

    # Demo back-office account created by scripts/seed_demo.py (fake credentials; empty = no account)
    DEMO_ADMIN_EMAIL: str = ""
    DEMO_ADMIN_PASSWORD: str = ""
    # Demo collaborator account (Collaborateur role) created by scripts/seed_demo.py; no password = no account
    DEMO_COLLABORATOR_EMAIL: str = "collaborateur@kumakaan.gn"
    DEMO_COLLABORATOR_PASSWORD: str = ""
    # Demo missions (published prompts with images and a beep) created at startup by scripts/init_db.py
    DEMO_MISSIONS: bool = False

    # --- Sécurité ----------------------------------------------------------
    SECRET_KEY: str = _DEV_SECRET
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 7
    PASSWORD_MIN_LENGTH: int = 12
    LOGIN_MAX_FAILURES: int = 5
    LOGIN_LOCK_MINUTES: int = 15
    LOGIN_FAILURE_WINDOW_MINUTES: int = 15  # au-delà, les échecs précédents sont oubliés
    RATE_LIMIT_PER_MINUTE: int = 120
    RATE_LIMIT_IP_CEILING_PER_MINUTE: int = 600  # all credentialed requests of one IP (many phones behind one IP)
    DEVICE_REGISTRATION_LIMIT_PER_HOUR: int = 10  # par adresse IP (un cybercafé, une école : plusieurs téléphones)

    # --- PostgreSQL --------------------------------------------------------
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "kumakaan"
    POSTGRES_PASSWORD: str = "kumakaan"
    POSTGRES_DB: str = "kumakaan"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DATABASE_URL_OVERRIDE: str | None = Field(
        default=None,
        description="URL complète qui remplace POSTGRES_* (production : URL Dokploy ; tests : sqlite+aiosqlite)",
    )

    # --- Redis (quotas partagés entre workers ; vide = compteurs en mémoire) --
    REDIS_URL: str = ""

    # --- Médias publics (guides vocaux, consignes audio, images) ------------
    MEDIA_ROOT: Path = Path("media")
    MEDIA_URL: str = "/media"
    MEDIA_MAX_UPLOAD_MB: int = 8

    # --- Voix des contributeurs (privées : jamais servies par Nginx) -------
    RECORDINGS_ROOT: Path = Path("storage/recordings")
    AUDIO_MAX_UPLOAD_MB: int = 10
    AUDIO_MIN_DURATION_MS: int = 800
    AUDIO_MAX_DURATION_MS: int = 120_000

    # --- Collecte -----------------------------------------------------------
    VALIDATION_VOTES_REQUIRED: int = 3  # « oui » (ou « non ») concordants pour valider (ou rejeter)
    TASKS_BATCH_MAX: int = 50  # consignes téléchargées d'un coup pour travailler hors connexion
    CONSENT_VERSION: str = "2026-12"

    # --- Mode Challenger : compte par téléphone ou email, points -------------
    CHALLENGER_CODE_TTL_MINUTES: int = 10
    CHALLENGER_CODE_MAX_ATTEMPTS: int = 5  # essais faux autorisés par code, ensuite il faut en redemander un
    CHALLENGER_CODES_PER_TARGET_PER_HOUR: int = 5  # évite d'inonder un numéro ou une boîte mail
    DEFAULT_PHONE_COUNTRY_CODE: str = "224"  # indicatif ajouté à un numéro saisi sans « + » (Guinée)
    POINTS_PER_VALIDATED_RECORDING: int = 10
    POINTS_PER_LISTENING: int = 2
    STREAK_BONUS_PER_DAY: int = 1  # points de bonus par jour consécutif, à partir du deuxième
    STREAK_BONUS_MAX: int = 7

    # --- Envoi d'emails (codes de confirmation) ---------------------------------
    # Développement : Mailpit, SMTP sur localhost:4126 (ou mailpit:1025 dans le compose racine).
    SMTP_HOST: str = ""  # vide = envoi d'email désactivé
    SMTP_PORT: int = 1025
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: str = ""
    SMTP_STARTTLS: bool = False
    SMTP_FROM: str = "Koumakaan <no-reply@kumakaan.gn>"

    # --- Observabilité -----------------------------------------------------
    LOG_LEVEL: str = "INFO"
    LOG_JSON: bool = False
    METRICS_TOKEN: str = ""  # production: /metrics answers only to "Authorization: Bearer <token>"; empty = 404

    # ----------------------------------------------------------------------
    # Champs calculés
    # ----------------------------------------------------------------------
    @computed_field  # type: ignore[prop-decorator]
    @property
    def DATABASE_URL(self) -> str:
        """URL SQLAlchemy asynchrone de la base (driver asyncpg), ou l'URL imposée par DATABASE_URL_OVERRIDE."""
        if self.DATABASE_URL_OVERRIDE:
            return self.DATABASE_URL_OVERRIDE
        return (
            f"postgresql+asyncpg://{self.POSTGRES_USER}:{self.POSTGRES_PASSWORD}"
            f"@{self.POSTGRES_HOST}:{self.POSTGRES_PORT}/{self.POSTGRES_DB}"
        )

    @field_validator("ADMIN_WEB_URL")
    @classmethod
    def _strip_trailing_slash(cls, value: str) -> str:
        """Retire le « / » final de l'adresse du back-office pour construire les liens sans doublon."""
        return value.strip().rstrip("/")

    @field_validator("DATABASE_URL_OVERRIDE", mode="before")
    @classmethod
    def _use_async_postgres_driver(cls, value: object) -> object:
        """Accepte l'URL PostgreSQL telle que la donne l'hébergeur et lui ajoute le driver asynchrone.

        « postgres:// » et « postgresql:// » deviennent « postgresql+asyncpg:// » ; une chaîne vide vaut None.

        Args:
            value: valeur brute lue dans l'environnement.

        Returns:
            L'URL utilisable par SQLAlchemy en asynchrone, None si vide, ou la valeur inchangée.
        """
        if not isinstance(value, str):
            return value
        value = value.strip()
        if not value:
            return None
        for prefix in ("postgresql://", "postgres://"):
            if value.startswith(prefix):
                return "postgresql+asyncpg://" + value[len(prefix) :]
        return value

    def _database_password(self) -> str | None:
        """Mot de passe réellement utilisé pour la base : celui de l'URL complète si elle est fournie.

        Returns:
            Le mot de passe PostgreSQL, ou None pour une base sans mot de passe (SQLite).
        """
        if self.DATABASE_URL_OVERRIDE:
            url = make_url(self.DATABASE_URL_OVERRIDE)
            return (url.password or "") if url.get_backend_name() == "postgresql" else None
        return self.POSTGRES_PASSWORD

    @model_validator(mode="after")
    def _refuse_dev_secrets_in_production(self) -> "Settings":
        """Bloque le démarrage en production si une valeur de développement est restée en place.

        Sont refusés : DEBUG actif, une clé secrète vide, par défaut, contenant « change-me » ou de moins
        de 32 caractères, et le mot de passe PostgreSQL par défaut (celui de DATABASE_URL_OVERRIDE s'il est fourni).

        Returns:
            Les paramètres, inchangés, s'ils sont acceptables.

        Raises:
            ValueError: valeur de développement détectée en production.
        """
        if self.ENVIRONMENT == "production":
            weak: list[str] = []
            if not self.SECRET_KEY or self.SECRET_KEY == _DEV_SECRET or "change-me" in self.SECRET_KEY.lower():
                weak.append("SECRET_KEY")
            elif len(self.SECRET_KEY) < 32:
                weak.append("SECRET_KEY (moins de 32 caractères)")
            password = self._database_password()
            if password is not None and (password in ("", "kumakaan") or "change-me" in password.lower()):
                weak.append(
                    "DATABASE_URL_OVERRIDE (mot de passe)" if self.DATABASE_URL_OVERRIDE else "POSTGRES_PASSWORD"
                )
            if self.DEBUG:
                weak.append("DEBUG (doit valoir false)")
            if weak:
                raise ValueError(f"Valeurs de développement interdites en production : {', '.join(weak)}")
        return self

    @property
    def is_production(self) -> bool:
        """Vrai en production : active les contrôles de sécurité stricts."""
        return self.ENVIRONMENT == "production"

    @property
    def is_test(self) -> bool:
        """Vrai pendant l'exécution des tests automatisés."""
        return self.ENVIRONMENT == "test"


@lru_cache
def get_settings() -> Settings:
    """Renvoie l'instance unique des paramètres (mise en cache).

    Returns:
        Les paramètres de l'application.
    """
    return Settings()


settings = get_settings()
