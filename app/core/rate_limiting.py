"""Ce fichier sert à limiter le nombre de requêtes par client (fenêtre glissante, Redis ou mémoire).

Sans Redis (développement, serveur unique), les compteurs sont gardés en mémoire du processus.
Avec plusieurs workers Gunicorn en production, renseigner REDIS_URL pour partager les compteurs.
"""

import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import Request

from app.core.config import settings
from app.core.exceptions import RateLimitError
from app.core.logging import get_logger


logger = get_logger(__name__)


class RateLimiter:
    """Limiteur à fenêtre glissante : sorted set Redis par clé, repli en mémoire si Redis est absent."""

    def __init__(self, redis_client: Any = None, limit: int | None = None, window_seconds: int = 60) -> None:
        """Initialise le limiteur.

        Args:
            redis_client: client Redis asynchrone (None : compteurs en mémoire).
            limit: requêtes autorisées par fenêtre (défaut : RATE_LIMIT_PER_MINUTE).
            window_seconds: durée par défaut de la fenêtre glissante.
        """
        self.redis = redis_client
        self.limit = limit or settings.RATE_LIMIT_PER_MINUTE
        self.window = window_seconds
        self._local: dict[str, deque[float]] = defaultdict(deque)

    def reset(self) -> None:
        """Vide les compteurs en mémoire (utilisé par les tests)."""
        self._local.clear()

    async def hit(self, key: str, limit: int | None = None, window: int | None = None) -> tuple[bool, int]:
        """Enregistre une requête et indique si elle est autorisée.

        Args:
            key: identifiant du client, préfixé par la portée.
            limit: limite spécifique (sinon la limite par défaut).
            window: fenêtre spécifique en secondes (sinon la fenêtre par défaut).

        Returns:
            (autorisée, requêtes restantes dans la fenêtre).
        """
        limit = limit or self.limit
        window = window or self.window
        now = time.time()
        if self.redis is not None:
            try:
                redis_key = f"ratelimit:{key}"
                pipe = self.redis.pipeline()
                pipe.zremrangebyscore(redis_key, 0, now - window)
                pipe.zadd(redis_key, {f"{now}": now})
                pipe.zcard(redis_key)
                pipe.expire(redis_key, window)
                _, _, count, _ = await pipe.execute()
                return count <= limit, max(0, limit - count)
            except Exception as exc:  # Redis indisponible → repli local
                logger.warning("rate_limit_redis_indisponible", error=str(exc))
        bucket = self._local[key]
        while bucket and bucket[0] < now - window:
            bucket.popleft()
        bucket.append(now)
        return len(bucket) <= limit, max(0, limit - len(bucket))


rate_limiter = RateLimiter()


def client_ip(request: Request) -> str:
    """Renvoie l'adresse IP du client (en-tête X-Forwarded-For posé par Nginx, sinon la connexion).

    Args:
        request: requête entrante.

    Returns:
        L'adresse IP, ou « inconnu ».
    """
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "inconnu"


def client_key(request: Request) -> str:
    """Détermine la clé de limitation d'une requête.

    Args:
        request: requête entrante.

    Returns:
        « user:<id> » si l'utilisateur est authentifié, sinon « ip:<adresse> ».
    """
    user_id = getattr(request.state, "user_id", None)
    return f"user:{user_id}" if user_id else f"ip:{client_ip(request)}"


def rate_limit(limit: int, scope: str, window_seconds: int = 60) -> Callable[[Request], Awaitable[None]]:
    """Fabrique une dépendance FastAPI imposant un quota à une route.

    Exemples :
        `@router.post("/login", dependencies=[Depends(rate_limit(10, "login"))])`
        `@router.post("", dependencies=[Depends(rate_limit(5, "adhesion", 3600))])` (5 envois par heure)

    Args:
        limit: requêtes autorisées par fenêtre.
        scope: nom de la portée (sépare les compteurs des différentes routes).
        window_seconds: durée de la fenêtre.

    Returns:
        La dépendance à déclarer sur la route.
    """

    async def _dependency(request: Request) -> None:
        """Refuse la requête si le quota de la portée est dépassé.

        Args:
            request: requête entrante.

        Raises:
            RateLimitError: quota dépassé.
        """
        allowed, _ = await rate_limiter.hit(f"{scope}:{client_key(request)}", limit, window_seconds)
        if not allowed:
            raise RateLimitError()

    return _dependency
