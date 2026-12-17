"""Ce fichier sert à définir les permissions (RBAC), leur catalogue et celles attribuées à chaque rôle.

Principe : un Linguiste prépare les consignes et contrôle les enregistrements ; un Analyste lit les statistiques
et exporte le jeu de données. Les voix sont des données personnelles : écouter et exporter sont des permissions
distinctes, tracées au journal.

Garde-fous du gestionnaire des permissions :
- le rôle Super-administrateur a toujours toutes les permissions ;
- `users:manage` lui est réservée ;
- seules les permissions du catalogue sont appliquées, une valeur inconnue en base est ignorée.
"""

from dataclasses import dataclass
from enum import StrEnum

from app.core.constants import RoleName


class Permission(StrEnum):
    """Permissions élémentaires « ressource:action » vérifiées par l'API."""

    DASHBOARD_READ = "dashboard:read"
    LANGUAGES_MANAGE = "languages:manage"  # langues et guides vocaux
    PROMPTS_READ = "prompts:read"
    PROMPTS_WRITE = "prompts:write"
    PROMPTS_PUBLISH = "prompts:publish"
    RECORDINGS_READ = "recordings:read"  # écouter les voix
    RECORDINGS_REVIEW = "recordings:review"  # valider, rejeter, transcrire
    CONTRIBUTORS_READ = "contributors:read"
    DATASET_EXPORT = "dataset:export"
    MODERATION_READ = "moderation:read"  # flagged voices, suspicious accounts, cross validators
    MODERATION_WRITE = "moderation:write"  # flag a voice, keep it or remove it
    REWARDS_MANAGE = "rewards:manage"  # reward offers and point exchange requests
    CAMPAIGNS_OWN = "campaigns:own"  # a collaborator creates and follows their own campaigns
    CAMPAIGNS_MANAGE = "campaigns:manage"  # see every campaign, activate or finish it
    SAMPLES_LISTEN = "samples:listen"  # listen to a few validated voices, without any speaker data
    USERS_MANAGE = "users:manage"
    AUDIT_READ = "audit:read"


@dataclass(frozen=True)
class PermissionInfo:
    """Description d'une permission pour l'écran « Rôles et permissions » du back-office."""

    group: str
    label: str
    description: str
    sensitive: bool = False  # donne accès à des voix, à des données personnelles ou à l'administration


CONTENT, VOICES, ADMIN, GENERAL = "Langues et consignes", "Voix collectées", "Administration", "Général"
REWARDS = "Points et récompenses"
CAMPAIGNS = "Campagnes"

PERMISSION_CATALOG: dict[Permission, PermissionInfo] = {
    Permission.DASHBOARD_READ: PermissionInfo(GENERAL, "Voir le tableau de bord", "Statistiques de collecte."),
    Permission.LANGUAGES_MANAGE: PermissionInfo(CONTENT, "Gérer les langues", "Langues et guides vocaux."),
    Permission.PROMPTS_READ: PermissionInfo(CONTENT, "Voir les consignes", "Y compris les brouillons."),
    Permission.PROMPTS_WRITE: PermissionInfo(CONTENT, "Rédiger les consignes", "Créer, modifier, audio et image."),
    Permission.PROMPTS_PUBLISH: PermissionInfo(CONTENT, "Publier les consignes", "Envoyer sur les téléphones."),
    Permission.RECORDINGS_READ: PermissionInfo(VOICES, "Écouter les enregistrements", "Voix des contributeurs.", True),
    Permission.RECORDINGS_REVIEW: PermissionInfo(
        VOICES, "Contrôler les enregistrements", "Valider, rejeter, transcrire.", True
    ),
    Permission.CONTRIBUTORS_READ: PermissionInfo(
        VOICES, "Voir les contributeurs", "Profils pseudonymes (âge, genre, région).", True
    ),
    Permission.DATASET_EXPORT: PermissionInfo(
        VOICES, "Exporter le jeu de données", "Manifeste CSV, tracé au journal en Avertissement.", True
    ),
    Permission.MODERATION_READ: PermissionInfo(
        VOICES, "Voir la modération", "Voix signalées, comptes suspects, validateurs croisés.", True
    ),
    Permission.MODERATION_WRITE: PermissionInfo(
        VOICES, "Modérer les voix", "Signaler une voix, la garder ou la retirer.", True
    ),
    Permission.REWARDS_MANAGE: PermissionInfo(
        REWARDS, "Gérer les récompenses", "Offres d'échange de points, demandes à servir ou refuser.", True
    ),
    Permission.CAMPAIGNS_OWN: PermissionInfo(
        CAMPAIGNS, "Gérer ses campagnes", "Créer une campagne, l'envoyer et suivre sa progression."
    ),
    Permission.CAMPAIGNS_MANAGE: PermissionInfo(
        CAMPAIGNS, "Gérer toutes les campagnes", "Voir toutes les campagnes, les activer ou les terminer."
    ),
    Permission.SAMPLES_LISTEN: PermissionInfo(
        CAMPAIGNS, "Écouter des échantillons", "Quelques voix validées, sans rien sur la personne qui parle."
    ),
    Permission.USERS_MANAGE: PermissionInfo(
        ADMIN, "Gérer les comptes et les rôles", "Réservée au Super-administrateur.", True
    ),
    Permission.AUDIT_READ: PermissionInfo(ADMIN, "Consulter le journal d'audit", "Qui a fait quoi, et d'où.", True),
}

RESERVED_PERMISSIONS: frozenset[str] = frozenset({Permission.USERS_MANAGE.value})
"""Permissions que seul le Super-administrateur peut avoir."""

ALL_PERMISSIONS: frozenset[str] = frozenset(p.value for p in Permission)

_BASE = {Permission.DASHBOARD_READ}

_LINGUIST = _BASE | {
    Permission.LANGUAGES_MANAGE,
    Permission.PROMPTS_READ,
    Permission.PROMPTS_WRITE,
    Permission.PROMPTS_PUBLISH,
    Permission.RECORDINGS_READ,
    Permission.RECORDINGS_REVIEW,
}

_ANALYST = _BASE | {
    Permission.PROMPTS_READ,
    Permission.RECORDINGS_READ,
    Permission.CONTRIBUTORS_READ,
    Permission.DATASET_EXPORT,
}

# A collaborator works only in their own space: no statistics, no voices with their speaker
_COLLABORATOR = {Permission.CAMPAIGNS_OWN, Permission.SAMPLES_LISTEN}

ROLE_PERMISSIONS: dict[RoleName, set[Permission]] = {
    RoleName.SUPER_ADMIN: set(Permission),
    RoleName.LINGUIST: _LINGUIST,
    RoleName.ANALYST: _ANALYST,
    RoleName.COLLABORATOR: _COLLABORATOR,
}


def is_system_role(name: str) -> bool:
    """Tell whether a role is one of the built-in roles.

    Args:
        name: role name.

    Returns:
        True for Super-administrateur, Linguiste, Analyste and Collaborateur; False for a custom role.
    """
    return name in {r.value for r in RoleName}


def default_permissions(role: RoleName | str) -> set[str]:
    """Donne les permissions par défaut d'un rôle, avant ajustements.

    Args:
        role: nom du rôle.

    Returns:
        Les permissions par défaut (vide pour un rôle personnalisé).
    """
    if not is_system_role(str(role)):
        return set()
    return {p.value for p in ROLE_PERMISSIONS[RoleName(role)]}


def permissions_for_role(role: RoleName | str, overrides: dict[str, bool] | None = None) -> set[str]:
    """Calcule les permissions effectives d'un rôle.

    Args:
        role: nom du rôle.
        overrides: ajustements enregistrés sur le rôle {permission: autorisée}, ex. {"news:publish": False}.

    Returns:
        L'ensemble des permissions accordées. Le Super-administrateur les a toutes, quels que soient les
        ajustements ; un rôle personnalisé n'a que celles accordées explicitement.
    """
    if str(role) == RoleName.SUPER_ADMIN:
        return set(ALL_PERMISSIONS)
    granted = default_permissions(role)
    for perm, allowed in (overrides or {}).items():
        if perm not in ALL_PERMISSIONS:
            continue  # permission retirée du code ou saisie à la main en base : ignorée
        if allowed:
            granted.add(perm)
        else:
            granted.discard(perm)
    return granted - RESERVED_PERMISSIONS


def overrides_for(role: RoleName | str, granted: set[str]) -> dict[str, bool]:
    """Calcule les ajustements à enregistrer pour qu'un rôle ait exactement les permissions voulues.

    Args:
        role: nom du rôle.
        granted: permissions voulues (déjà validées).

    Returns:
        Les écarts avec les permissions par défaut, triés : {permission: True} ajoutée, {permission: False} retirée.
    """
    default = default_permissions(role)
    changes = {perm: True for perm in granted - default} | {perm: False for perm in default - granted}
    return dict(sorted(changes.items()))


def has_permissions(granted: set[str], *required: Permission | str) -> bool:
    """Indique si toutes les permissions requises sont accordées.

    Args:
        granted: permissions de l'utilisateur.
        *required: permissions exigées.

    Returns:
        True si chaque permission exigée est accordée.
    """
    return all(str(p) in granted for p in required)
