"""Ce fichier sert à définir les schémas des comptes, des rôles, de l'authentification et du journal."""

from datetime import datetime
from typing import Any

from pydantic import EmailStr, Field, field_validator

from app.core.config import settings
from app.schemas.common.base import InputModel, ORMModel


def _check_strength(value: str) -> str:
    """Vérifie la robustesse d'un mot de passe (longueur, lettres et chiffres).

    Args:
        value: mot de passe proposé.

    Returns:
        Le mot de passe, inchangé.

    Raises:
        ValueError: mot de passe trop faible.
    """
    if len(value) < settings.PASSWORD_MIN_LENGTH:
        raise ValueError(f"Le mot de passe doit contenir au moins {settings.PASSWORD_MIN_LENGTH} caractères.")
    if not any(c.isalpha() for c in value) or not any(c.isdigit() for c in value):
        raise ValueError("Le mot de passe doit contenir au moins une lettre et un chiffre.")
    return value


class LoginRequest(InputModel):
    """Identifiants de connexion."""

    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class RefreshRequest(InputModel):
    """Demande de renouvellement du jeton d'accès."""

    refresh_token: str = Field(max_length=2048)


class TokenResponse(ORMModel):
    """Jetons d'accès et de renouvellement."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int = Field(description="Durée de validité du jeton d'accès, en secondes.")


class UserOut(ORMModel):
    """Compte du back-office."""

    id: str
    email: str
    full_name: str
    role: str = Field(validation_alias="role_name")
    is_active: bool
    last_login_at: datetime | None = None
    invitation_pending: bool = Field(description="Vrai tant que la personne n'a pas choisi son mot de passe.")


class MeOut(UserOut):
    """Profil de l'utilisateur connecté, avec ses permissions (le frontend masque les menus en fonction)."""

    permissions: list[str] = []


class UserCreate(InputModel):
    """Création d'un compte par un super-administrateur."""

    email: EmailStr
    full_name: str = Field(min_length=2, max_length=150)
    role: str = Field(max_length=60)


class UserInvitedOut(UserOut):
    """Compte créé ou réinvité, avec le résultat de l'envoi de l'email d'invitation."""

    invitation_email_sent: bool = Field(description="Faux si l'email n'a pas pu partir : renvoyez l'invitation.")


class InvitationInfo(ORMModel):
    """Personne à qui l'invitation est destinée (affichée sur la page de choix du mot de passe)."""

    email: str
    full_name: str


class InvitationAccept(InputModel):
    """Choix du mot de passe à partir du lien reçu par email."""

    token: str = Field(min_length=1, max_length=200)
    password: str = Field(max_length=128)

    @field_validator("password")
    @classmethod
    def _password_strength(cls, value: str) -> str:
        """Refuse un mot de passe trop faible."""
        return _check_strength(value)


class UserUpdate(InputModel):
    """Modification partielle d'un compte."""

    not_nullable = frozenset({"full_name", "role", "is_active"})

    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    role: str | None = Field(default=None, max_length=60)
    is_active: bool | None = None


class PasswordChange(InputModel):
    """Changement de mot de passe par son titulaire."""

    current_password: str = Field(max_length=128)
    new_password: str = Field(max_length=128)

    @field_validator("new_password")
    @classmethod
    def _password_strength(cls, value: str) -> str:
        """Refuse un mot de passe trop faible."""
        return _check_strength(value)


class RoleOut(ORMModel):
    """Rôle et ses ajustements de permissions."""

    id: int
    name: str
    description: str | None = None
    permission_overrides: dict[str, bool] = {}


class AuditLogOut(ORMModel):
    """Entrée du journal d'audit."""

    id: str
    at: datetime
    actor: str
    action: str
    module: str
    resource: str | None = None
    result: str
    level: str
    ip_address: str | None = None
    details: dict[str, Any] = {}
