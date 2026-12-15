"""Ce fichier sert à créer le moteur SQLAlchemy asynchrone et à fournir les sessions de base de données."""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings


def _build_engine() -> AsyncEngine:
    """Construit le moteur asynchrone.

    Pool configuré pour PostgreSQL ; aucun pool en test (chaque test peut avoir sa propre boucle asyncio).

    Returns:
        Le moteur SQLAlchemy.
    """
    kwargs: dict = {"echo": False, "pool_pre_ping": True}
    if settings.is_test:
        kwargs["poolclass"] = NullPool
    elif settings.DATABASE_URL.startswith("postgresql"):
        kwargs.update(pool_size=settings.DB_POOL_SIZE, max_overflow=settings.DB_MAX_OVERFLOW, pool_recycle=1800)
    return create_async_engine(settings.DATABASE_URL, **kwargs)


engine: AsyncEngine = _build_engine()
SessionFactory = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession, autoflush=False)


async def get_session() -> AsyncIterator[AsyncSession]:
    """Dépendance FastAPI : une session par requête, validée à la fin, annulée en cas d'erreur.

    Yields:
        La session de la requête.
    """
    async with SessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


@asynccontextmanager
async def session_scope() -> AsyncIterator[AsyncSession]:
    """Ouvre une transaction hors requête HTTP (scripts, tâches de fond).

    Yields:
        La session ; validée à la sortie du bloc, annulée en cas d'exception.
    """
    async with SessionFactory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def dispose_engine() -> None:
    """Ferme le pool de connexions (arrêt de l'application)."""
    await engine.dispose()
