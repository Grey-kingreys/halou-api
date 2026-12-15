"""Ce fichier sert à définir la base déclarative SQLAlchemy, les mixins communs et la génération d'identifiants."""

import secrets
import uuid
from datetime import UTC, datetime

from sqlalchemy import JSON, DateTime, MetaData, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncAttrs
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


# Convention de nommage : noms de contraintes déterministes pour Alembic
NAMING_CONVENTION = {
    "ix": "ix_%(column_0_label)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}

# JSONB en production (indexable), JSON standard pour les tests SQLite
JSONType = JSON().with_variant(JSONB(), "postgresql")


class Base(AsyncAttrs, DeclarativeBase):
    """Classe mère de tous les modèles ORM (convention de nommage des contraintes pour Alembic)."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)

    def to_dict(self) -> dict:
        """Sérialise les colonnes du modèle (audit, tests).

        Returns:
            Un dictionnaire {nom de colonne: valeur}.
        """
        return {c.name: getattr(self, c.name) for c in self.__table__.columns}


def utcnow() -> datetime:
    """Renvoie l'horodatage courant en UTC (avec fuseau).

    Returns:
        La date et l'heure courantes.
    """
    return datetime.now(UTC)


def as_utc(value: datetime | None) -> datetime | None:
    """Garantit une date avec fuseau (SQLite, utilisé par les tests, renvoie des dates naïves en UTC).

    Args:
        value: date éventuellement naïve.

    Returns:
        La date avec fuseau UTC si elle était naïve, inchangée sinon ; None reste None.
    """
    if value is None or value.tzinfo is not None:
        return value
    return value.replace(tzinfo=UTC)


def new_id() -> str:
    """Génère un identifiant technique UUID4.

    Returns:
        L'identifiant sous forme de chaîne.
    """
    return str(uuid.uuid4())


def new_reference(prefix: str) -> str:
    """Génère un identifiant lisible, ex. « LG-7F3A9C ».

    Args:
        prefix: préfixe du type d'objet (voir app/core/constants.ID_PREFIXES).

    Returns:
        L'identifiant préfixé.
    """
    return f"{prefix}-{secrets.token_hex(3).upper()}"


class TimestampMixin:
    """Ajoute les colonnes `created_at` et `updated_at` (UTC), renseignées automatiquement."""

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), default=utcnow, onupdate=utcnow, nullable=False
    )
