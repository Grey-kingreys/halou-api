"""Ce fichier sert à configurer la journalisation structurée (structlog) et le masquage des données sensibles."""

import logging
import sys
from typing import Any

import structlog


# Clés dont la valeur ne doit jamais apparaître en clair dans les journaux
_SENSITIVE_KEYS = {
    "password",
    "mot_de_passe",
    "token",
    "access_token",
    "refresh_token",
    "secret",
    "authorization",
    "cookie",
    "phone",
    "telephone",
    "code",
    "dev_code",
}


def _redact(_: Any, __: str, event_dict: dict[str, Any]) -> dict[str, Any]:
    """Processeur structlog : remplace les valeurs sensibles (mots de passe, jetons, téléphones) par « *** ».

    Args:
        _: logger (non utilisé).
        __: nom de la méthode de log (non utilisé).
        event_dict: champs de l'événement journalisé.

    Returns:
        Les champs de l'événement, valeurs sensibles masquées.
    """
    for key in list(event_dict.keys()):
        if key.lower() in _SENSITIVE_KEYS:
            event_dict[key] = "***"
    return event_dict


def configure_logging(level: str = "INFO", json_logs: bool = False, service: str = "api") -> None:
    """Configure structlog et le module logging standard (uvicorn, SQLAlchemy…).

    Args:
        level: niveau minimal (DEBUG, INFO, WARNING…).
        json_logs: True pour une sortie JSON (production).
        service: nom du processus ajouté à chaque log.
    """
    shared_processors: list[Any] = [
        structlog.contextvars.merge_contextvars,  # injecte correlation_id, user_id...
        structlog.stdlib.add_log_level,
        structlog.stdlib.add_logger_name,
        structlog.processors.TimeStamper(fmt="iso", utc=True),
        _redact,
        structlog.processors.StackInfoRenderer(),
    ]
    renderer: Any = structlog.processors.JSONRenderer() if json_logs else structlog.dev.ConsoleRenderer()

    structlog.configure(
        processors=[*shared_processors, structlog.stdlib.ProcessorFormatter.wrap_for_formatter],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=True,
    )

    # Les logs des bibliothèques tierces passent par le même formateur
    formatter = structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=shared_processors,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.format_exc_info,
            renderer,
        ],
    )
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(formatter)
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level.upper())
    structlog.contextvars.bind_contextvars(service=service)

    for noisy in ("httpx", "httpcore", "asyncio", "PIL"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    # Uvicorn journalise déjà chaque requête : nos lignes « requete_http » (corrélation, durée) suffisent
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def get_logger(name: str | None = None) -> structlog.stdlib.BoundLogger:
    """Renvoie un logger structuré nommé.

    Args:
        name: nom du logger (en général `__name__`).

    Returns:
        Le logger structlog.
    """
    return structlog.get_logger(name)
