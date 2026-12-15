"""Ce fichier sert à gérer l'identifiant de corrélation des requêtes et des appels sortants."""

import uuid
from contextvars import ContextVar

import structlog


CORRELATION_HEADER = "X-Correlation-ID"
_correlation_id: ContextVar[str | None] = ContextVar("correlation_id", default=None)


def new_correlation_id() -> str:
    """Génère un nouvel identifiant de corrélation.

    Returns:
        Un UUID4 hexadécimal.
    """
    return uuid.uuid4().hex


def bind_correlation_id(correlation_id: str) -> None:
    """Associe un identifiant au contexte courant (journaux et propagation).

    Args:
        correlation_id: identifiant à associer.
    """
    _correlation_id.set(correlation_id)
    structlog.contextvars.bind_contextvars(correlation_id=correlation_id)


def get_correlation_id() -> str:
    """Renvoie l'identifiant courant, créé s'il n'existe pas (scripts, tâches).

    Returns:
        L'identifiant de corrélation.
    """
    current = _correlation_id.get()
    if current is None:
        current = new_correlation_id()
        bind_correlation_id(current)
    return current
