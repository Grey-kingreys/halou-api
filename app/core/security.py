"""Ce fichier sert à hacher les mots de passe (Argon2) et à signer / vérifier les jetons JWT."""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

import jwt
from pwdlib import PasswordHash
from pwdlib.hashers.argon2 import Argon2Hasher

from app.core.config import settings
from app.core.exceptions import AuthenticationError


TokenType = Literal["access", "refresh"]

_hasher = PasswordHash((Argon2Hasher(),))


# ---------------------------------------------------------------------------
# Mots de passe
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    """Hache un mot de passe avec Argon2id (paramètres recommandés par pwdlib).

    Args:
        password: mot de passe en clair.

    Returns:
        Le hash encodé (algorithme et sel inclus).
    """
    return _hasher.hash(password)


def verify_password(password: str, hashed: str) -> bool:
    """Vérifie un mot de passe contre son hash (comparaison en temps constant).

    Args:
        password: mot de passe en clair.
        hashed: hash enregistré.

    Returns:
        True si le mot de passe correspond.
    """
    try:
        return _hasher.verify(password, hashed)
    except Exception:
        return False


def dummy_verify() -> None:
    """Exécute une vérification factice : même durée de réponse qu'un compte existe ou non."""
    verify_password("factice", _DUMMY_HASH)


_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


# ---------------------------------------------------------------------------
# Jetons JWT
# ---------------------------------------------------------------------------
def create_token(
    subject: str,
    token_type: TokenType = "access",
    extra: dict[str, Any] | None = None,
    lifetime: timedelta | None = None,
) -> str:
    """Crée un jeton JWT signé.

    Args:
        subject: identifiant de l'utilisateur (claim `sub`).
        token_type: « access » ou « refresh ».
        extra: claims supplémentaires (rôle, nom…).
        lifetime: durée de validité imposée (sinon : configuration).

    Returns:
        Le jeton encodé.
    """
    now = datetime.now(UTC)
    lifetime = lifetime or (
        timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
        if token_type == "access"
        else timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS)
    )
    payload: dict[str, Any] = {
        "sub": subject,
        "type": token_type,
        "iat": now,
        "exp": now + lifetime,
        "jti": secrets.token_hex(8),
        **(extra or {}),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_token(token: str, expected_type: TokenType = "access") -> dict[str, Any]:
    """Décode et valide un jeton JWT.

    Args:
        token: jeton reçu.
        expected_type: type attendu (« access » ou « refresh »).

    Returns:
        Les claims du jeton.

    Raises:
        AuthenticationError: jeton expiré, invalide ou de mauvais type.
    """
    try:
        payload = jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])
    except jwt.ExpiredSignatureError as exc:
        raise AuthenticationError("Session expirée, veuillez vous reconnecter.") from exc
    except jwt.InvalidTokenError as exc:
        raise AuthenticationError("Jeton invalide.") from exc
    if payload.get("type") != expected_type:
        raise AuthenticationError("Type de jeton inattendu.")
    return payload
