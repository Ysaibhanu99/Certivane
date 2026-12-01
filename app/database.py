"""
Certivane — Database Connection & Session Management
"""

from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.orm import DeclarativeBase
from config.settings import get_settings

settings = get_settings()

class Base(DeclarativeBase):
    pass


try:
    engine = create_async_engine(
        settings.DATABASE_URL,
        echo=False,
        pool_size=20,
        max_overflow=10,
        pool_pre_ping=True,
    )
    AsyncSessionLocal = async_sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )
except Exception as _e:
    # Allows model definitions, offline verification, and self-checks
    # to import Base without requiring a live asyncpg driver on the local host.
    engine = None
    AsyncSessionLocal = None


async def get_db() -> AsyncSession:
    """FastAPI dependency: yields an async database session."""
    if AsyncSessionLocal is None:
        raise RuntimeError("Database engine not initialized. Please verify asyncpg is installed.")
    async with AsyncSessionLocal() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
        finally:
            await session.close()
