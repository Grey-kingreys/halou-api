"""Ce fichier sert à initialiser puis libérer les ressources partagées au démarrage et à l'arrêt de l'API."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.core.config import settings
from app.core.logging import configure_logging, get_logger
from app.core.rate_limiting import rate_limiter


logger = get_logger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Initialise les ressources partagées puis les libère à l'arrêt.

    Ordre : journalisation, Redis (optionnel). Phase 2 : graphes LangGraph de l'assistant.

    Args:
        app: application FastAPI (les ressources sont exposées dans `app.state`).

    Yields:
        Rien : l'application sert les requêtes pendant ce temps.
    """
    configure_logging(settings.LOG_LEVEL, settings.LOG_JSON, service="api")
    logger.info("demarrage", app=settings.APP_NAME, environment=settings.ENVIRONMENT)

    redis_client = None
    if settings.REDIS_URL and not settings.is_test:
        try:
            from redis.asyncio import Redis

            redis_client = Redis.from_url(settings.REDIS_URL, decode_responses=True)
            await redis_client.ping()
            rate_limiter.redis = redis_client
        except Exception as exc:
            logger.warning("redis_indisponible", error=str(exc))
            redis_client = None
    app.state.redis = redis_client

    logger.info("application_prete")
    try:
        yield
    finally:
        logger.info("arret_en_cours")
        if redis_client is not None:
            await redis_client.aclose()
        from app.database.session import dispose_engine

        await dispose_engine()
        logger.info("arret_termine")
