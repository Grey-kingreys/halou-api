"""Ce fichier sert à définir les schémas du gestionnaire des rôles et des permissions (super-administrateur)."""

from datetime import datetime

from pydantic import Field, field_validator

from app.core.permissions import ALL_PERMISSIONS
from app.schemas.common.base import InputModel, ORMModel


class PermissionOut(ORMModel):
    """Permission du catalogue, telle qu'affichée dans la matrice « Rôles et permissions »."""

    code: str = Field(description="Valeur vérifiée par l'API, ex. « news:publish ».")
    group: str = Field(description="Regroupement à l'écran : Général, Contenus du site, Données personnelles…")
    label: str
    description: str
    sensitive: bool = Field(description="Donne accès à des données personnelles ou à l'administration.")
    reserved: bool = Field(description="Réservée au Super-administrateur : case non cochable pour les autres rôles.")


class RoleDetailOut(ORMModel):
    """Rôle avec ses permissions effectives et de quoi afficher les écarts avec les valeurs par défaut."""

    id: int
    name: str
    description: str | None = None
    is_system: bool = Field(description="Rôle prévu par le cahier des charges : ni renommable, ni supprimable.")
    is_locked: bool = Field(description="Super-administrateur : toutes les permissions, non modifiables.")
    permissions: list[str] = Field(description="Permissions effectives, triées.")
    default_permissions: list[str] = Field(description="Permissions par défaut (bouton « Rétablir »).")
    users_count: int = Field(description="Comptes ayant ce rôle, actifs ou non.")
    updated_at: datetime | None = None


def _check_codes(value: list[str] | None) -> list[str] | None:
    """Refuse les permissions inconnues et retire les doublons.

    Args:
        value: permissions reçues.

    Returns:
        Les permissions, sans doublon et triées.

    Raises:
        ValueError: permission absente du catalogue.
    """
    if value is None:
        return None
    unknown = sorted(set(value) - ALL_PERMISSIONS)
    if unknown:
        raise ValueError(f"Permission inconnue : {', '.join(unknown)}.")
    return sorted(set(value))


class RoleCreate(InputModel):
    """Création d'un rôle personnalisé."""

    name: str = Field(min_length=2, max_length=60)
    description: str | None = Field(default=None, max_length=255)
    permissions: list[str] = Field(default_factory=list, max_length=50)

    _codes = field_validator("permissions")(_check_codes)


class RoleUpdate(InputModel):
    """Modification d'un rôle : nom et description (rôle personnalisé), permissions (sauf Super-administrateur).

    `permissions` est la liste complète voulue, pas un ajout : la matrice envoie toutes les cases cochées.
    """

    not_nullable = frozenset({"name", "permissions"})

    name: str | None = Field(default=None, min_length=2, max_length=60)
    description: str | None = Field(default=None, max_length=255)
    permissions: list[str] | None = Field(default=None, max_length=50)

    _codes = field_validator("permissions")(_check_codes)
