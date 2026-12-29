from typing import Generator
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, Session
from app.core.config import settings
from app.core.logging import logger

# Normalize postgres:// to postgresql:// for compatibility with Render, Supabase, Neon
db_url = settings.DATABASE_URL
if db_url.startswith("postgres://"):
    db_url = db_url.replace("postgres://", "postgresql://", 1)

connect_args = {"check_same_thread": False} if db_url.startswith("sqlite") else {}

engine_kwargs = {
    "connect_args": connect_args,
    "pool_pre_ping": True,
    "echo": False
}

if not db_url.startswith("sqlite"):
    engine_kwargs.update({
        "pool_size": 10,
        "max_overflow": 20,
        "pool_recycle": 1800,
    })

# Create SQLAlchemy 2.0 Engine with Production Connection Pooling
engine = create_engine(
    db_url,
    **engine_kwargs
)

SessionLocal = sessionmaker(
    autocommit=False,
    autoflush=False,
    bind=engine,
    expire_on_commit=False
)


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


_PGVECTOR_AVAILABLE: bool | None = None


def is_pgvector_available() -> bool:
    """Return True only when connected to PostgreSQL and the `vector` extension is loaded."""
    global _PGVECTOR_AVAILABLE
    if _PGVECTOR_AVAILABLE is not None:
        return _PGVECTOR_AVAILABLE
    if engine.dialect.name != "postgresql":
        _PGVECTOR_AVAILABLE = False
        return False
    try:
        with engine.connect() as conn:
            ver = conn.execute(text("SELECT extversion FROM pg_extension WHERE extname = 'vector';")).scalar()
            _PGVECTOR_AVAILABLE = bool(ver)
    except Exception:
        _PGVECTOR_AVAILABLE = False
    return _PGVECTOR_AVAILABLE


def check_db_connection() -> dict:
    try:
        with engine.connect() as conn:
            if engine.dialect.name == "sqlite":
                res = conn.execute(text("SELECT sqlite_version();")).scalar()
                return {"status": "connected", "database": "SQLite", "version": res}
            else:
                res = conn.execute(text("SELECT version();")).scalar()
                return {"status": "connected", "database": "PostgreSQL", "version": res}
    except Exception as e:
        logger.error(f"Database connection check failed: {str(e)}")
        return {"status": "error", "message": str(e)}

