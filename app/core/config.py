"""Ce fichier sert à lire, valider et exposer la configuration de l'application (variables d'environnement)."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, computed_field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


_DEV_SECRET = "dev-secret-key-change-me-dev-secret-key-change-me"


class Settings(BaseSettings):
    """Paramètres de la plateforme lus depuis l'environnement (et le fichier .env), regroupés par domaine."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- Application -------------------------------------------------------
    APP_NAME: str = "KUMA API"
    ENVIRONMENT: Literal["development", "staging", "production", "test"] = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    TIMEZONE: str = "Africa/Conakry"
    PUBLIC_SITE_URL: str = "http://localhost:5173"
    CORS_ORIGINS: list[str] = ["http://localhost:4101", "http://localhost:4102"]

    # Demo back-office account created by scripts/seed_demo.py (fake credentials; empty = no account)
    DEMO_ADMIN_EMAIL: str = ""
    DEMO_ADMIN_PASSWORD: str = ""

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
    DEVICE_REGISTRATION_LIMIT_PER_HOUR: int = 30  # par adresse IP (un cybercafé, une école : plusieurs téléphones)

    # --- PostgreSQL --------------------------------------------------------
    POSTGRES_HOST: str = "localhost"
    POSTGRES_PORT: int = 5432
    POSTGRES_USER: str = "kuma"
    POSTGRES_PASSWORD: str = "kuma"
    POSTGRES_DB: str = "kuma"
    DB_POOL_SIZE: int = 10
    DB_MAX_OVERFLOW: int = 20
    DATABASE_URL_OVERRIDE: str | None = Field(default=None, description="URL complète (tests : sqlite+aiosqlite)")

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
    VALIDATION_VOTES_REQUIRED: int = 2  # API-08 : « oui » (ou « non ») concordants pour valider (ou rejeter)
    TASKS_BATCH_MAX: int = 50  # voix à écouter téléchargées d'un coup
    MISSION_DEFAULT_QUOTA: int = 5  # API-01 : voix visées par mission et par langue (5 en démo)
    MISSION_BATCH_SIZE: int = 10  # API-03 : missions réservées d'un coup
    MISSION_RESERVATION_HOURS: int = 48  # API-03 : durée de la réservation

    # --- Mode Challenger -----------------------------------------------------
    POINTS_RECORDING: int = 10  # CHA-05 : voix validée
    POINTS_VALIDATION: int = 2  # CHA-05 : avis qui va dans le sens de la décision
    STREAK_BONUS_PER_DAY: int = 2  # CHA-06 : 2e jour +2, 3e jour +4… plafonné
    STREAK_BONUS_MAX: int = 10
    CODE_TTL_MINUTES: int = 10
    CODE_MAX_ATTEMPTS: int = 5
    CODE_SENDS_PER_HOUR: int = 5  # par téléphone et par destinataire
    SMS_PROVIDER: Literal["simulation"] = "simulation"  # démo : le code est journalisé et renvoyé hors production
    CONSENT_VERSION: str = "2026-12"

    # --- Observabilité -----------------------------------------------------
    LOG_LEVEL: str = "INFO"
    LOG_JSON: bool = False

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

    @model_validator(mode="after")
    def _refuse_dev_secrets_in_production(self) -> "Settings":
        """Bloque le démarrage en production si une valeur de développement est restée en place.

        Sont refusés : DEBUG actif, une clé secrète vide, par défaut, contenant « change-me » ou de moins
        de 32 caractères, et le mot de passe PostgreSQL par défaut.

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
            if self.POSTGRES_PASSWORD in ("", "kuma") or "change-me" in self.POSTGRES_PASSWORD.lower():
                weak.append("POSTGRES_PASSWORD")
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
