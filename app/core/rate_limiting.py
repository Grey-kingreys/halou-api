"""Ce fichier sert à limiter le nombre de requêtes par client (fenêtre glissante, Redis ou mémoire).

Sans Redis (développement, serveur unique), les compteurs sont gardés en mémoire du processus.
Avec plusieurs workers Gunicorn en production, renseigner REDIS_URL pour partager les compteurs.
"""

import hashlib
import secrets
import time
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import Request

from app.core.config import settings
from app.core.exceptions import RateLimitError
from app.core.logging import get_logger


logger = get_logger(__name__)

RATE_LIMIT_WINDOW_SECONDS = 60
DEVICE_TOKEN_HEADER = "x-device-token"  # noqa: S105 (header name, not a secret)
# Public read routes (language list, offline packs, profile options) are hit by phones that have no token yet,
# often behind one shared operator IP (CGNAT), so their per-IP quota is wider than a single device's
PUBLIC_IP_LIMIT_PER_MINUTE = 300
PUBLIC_PATH_PREFIXES = (f"{settings.API_V1_PREFIX}/languages", f"{settings.API_V1_PREFIX}/profile-options")

# Sliding windows of several counters, checked and recorded atomically in one round trip.
# KEYS: counters. ARGV: now, window, member, then one limit per key.
# The request is recorded in every counter only when all of them have room: a rejected request uses up nothing,
# so a phone over its own quota does not eat the IP ceiling shared with the other phones.
# Returns {allowed (0 or 1), requests left in the first counter}.
_HIT_ALL_SCRIPT = """
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local remaining = 0
for i, key in ipairs(KEYS) do
    redis.call('ZREMRANGEBYSCORE', key, 0, now - window)
    local count = redis.call('ZCARD', key)
    local limit = tonumber(ARGV[3 + i])
    if count >= limit then
        return {0, 0}
    end
    if i == 1 then
        remaining = limit - count - 1
    end
end
for _, key in ipairs(KEYS) do
    redis.call('ZADD', key, now, ARGV[3])
    redis.call('EXPIRE', key, window)
end
return {1, remaining}
"""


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

    async def hit_all(self, checks: list[tuple[str, int]]) -> tuple[bool, int]:
        """Record one request in several counters at once, only if every counter still has room.

        With Redis this is a single round trip (one EVAL of a Lua script, atomic across workers).

        Args:
            checks: (key, limit per window) pairs; the first one is reported as the remaining count.

        Returns:
            (allowed, requests left in the first counter).
        """
        now = time.time()
        window = self.window
        if self.redis is not None:
            try:
                keys = [f"ratelimit:{key}" for key, _ in checks]
                member = f"{now}-{secrets.token_hex(4)}"  # unique even when two requests share a timestamp
                limits = [limit for _, limit in checks]
                allowed, remaining = await self.redis.eval(
                    _HIT_ALL_SCRIPT, len(keys), *keys, now, window, member, *limits
                )
                return bool(allowed), int(remaining)
            except Exception as exc:  # Redis down: fall back to local counters
                logger.warning("rate_limit_redis_indisponible", error=str(exc))
        buckets = []
        for key, limit in checks:
            bucket = self._local[key]
            while bucket and bucket[0] < now - window:
                bucket.popleft()
            if len(bucket) >= limit:
                return False, 0
            buckets.append(bucket)
        for bucket in buckets:
            bucket.append(now)
        return True, checks[0][1] - len(buckets[0])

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


def _short_hash(value: str) -> str:
    """Hash a credential so it never appears in a counter key (Redis keys can be listed)."""
    return hashlib.sha256(value.encode()).hexdigest()[:16]


def credential_key(request: Request) -> str | None:
    """Key of the credential sent with a request (hashed, never verified here).

    Args:
        request: incoming request.

    Returns:
        « device:<hash> » for an X-Device-Token, « session:<hash> » for a Bearer token, None otherwise.
    """
    if device_token := request.headers.get(DEVICE_TOKEN_HEADER):
        return f"device:{_short_hash(device_token)}"
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer ") and (session_token := authorization[7:].strip()):
        return f"session:{_short_hash(session_token)}"
    return None


def global_quota_checks(request: Request) -> list[tuple[str, int]]:
    """Choose the counters (key, limit per minute) the global middleware applies to a request.

    - /media: exempt (one voice screen loads dozens of files, never worth a 429).
    - public routes (PUBLIC_PATH_PREFIXES): PUBLIC_IP_LIMIT_PER_MINUTE per IP, whatever the credential.
    - with a device token or a Bearer token: RATE_LIMIT_PER_MINUTE for that token, and every credentialed
      request of the IP together under RATE_LIMIT_IP_CEILING_PER_MINUTE.
    - without credential: RATE_LIMIT_PER_MINUTE per IP.

    The credential is only hashed, never verified: no database access before routing. Forged tokens each get
    a fresh counter, but all of them together stay under the IP ceiling.

    Args:
        request: incoming request.

    Returns:
        The counters to hit, the first one being the one reported in X-RateLimit-Remaining. Empty when exempt.
    """
    path = request.url.path
    if path.startswith(f"{settings.MEDIA_URL}/"):
        return []
    ip = client_ip(request)
    if path.startswith(PUBLIC_PATH_PREFIXES):
        return [(f"public:ip:{ip}", PUBLIC_IP_LIMIT_PER_MINUTE)]
    if credential := credential_key(request):
        return [
            (credential, settings.RATE_LIMIT_PER_MINUTE),
            (f"ceiling:ip:{ip}", settings.RATE_LIMIT_IP_CEILING_PER_MINUTE),
        ]
    return [(f"ip:{ip}", settings.RATE_LIMIT_PER_MINUTE)]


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
