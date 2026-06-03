import os
import tomllib
from pathlib import Path
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker, AsyncSession
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Read config.toml database url if available
config_path = Path(__file__).resolve().parent.parent / "config.toml"
config_db_url = None
if config_path.exists():
    try:
        with open(config_path, "rb") as f:
            config_data = tomllib.load(f)
            config_db_url = config_data.get("database", {}).get("url")
    except Exception:
        pass

DATABASE_URL = (
    config_db_url or
    os.getenv("DATABASE_URL") or
    "postgresql+asyncpg://postgres:postgres@localhost:5432/ecom_stress"
)

# Normalize postgresql driver prefix for asyncpg compatibility
if DATABASE_URL.startswith("postgresql://"):
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)

# Connection pool setup: pool_size=5 (min) and max_overflow=45 (max pool capacity = 5 + 45 = 50)
# Pool pre-ping enables checking connection liveness before checkout
engine = create_async_engine(
    DATABASE_URL,
    pool_size=5,
    max_overflow=45,
    pool_recycle=1800,
    pool_pre_ping=True
)

# Session factory for generating async sessions
async_session_factory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False
)

async def get_session() -> AsyncSession:
    """FastAPI dependency yielding async sessions using an async context manager."""
    async with async_session_factory() as session:
        yield session
