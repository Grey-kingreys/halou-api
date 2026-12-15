"""Ce fichier sert à vérifier l'état des dépendances (base de données, Redis)."""

import time
from typing import Any

from sqlalchemy import text


async def check_database() -> dict[str, Any]:
    """Vérifie la base par un SELECT 1 et mesure la latence.

    Returns:
        L'état et la latence en ms.
    """
    from app.database.session import engine

    start = time.perf_counter()
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        return {"status": "ok", "latency_ms": round((time.perf_counter() - start) * 1000, 1)}
    except Exception as exc:
        return {"status": "error", "error": type(exc).__name__}


async def check_redis(redis_client: Any) -> dict[str, Any]:
    """Vérifie Redis par un PING.

    Args:
        redis_client: client Redis (None si non configuré).

    Returns:
        L'état (« absent » si Redis n'est pas configuré).
    """
    if redis_client is None:
        return {"status": "absent"}
    try:
        await redis_client.ping()
        return {"status": "ok"}
    except Exception as exc:
        return {"status": "error", "error": type(exc).__name__}


async def readiness(redis_client: Any = None) -> dict[str, Any]:
    """Agrège l'état de toutes les dépendances.

    Args:
        redis_client: client Redis.

    Returns:
        L'état de chaque dépendance ; `ready` dépend de la base et de Redis s'il est configuré.
    """
    db = await check_database()
    redis = await check_redis(redis_client)
    ready = db["status"] == "ok" and redis["status"] in ("ok", "absent")
    return {"ready": ready, "database": db, "redis": redis}
