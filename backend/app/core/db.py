import logging

from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.core.config import settings

log = logging.getLogger("recare.db")

engine = create_engine(settings.database_url(), pool_pre_ping=True, future=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


TROUBLESHOOTING = (
    "Database connection failed. Troubleshooting: (1) make sure PostgreSQL is running on "
    f"{settings.DB_HOST}:{settings.DB_PORT}; (2) verify DB_USER/DB_PASSWORD in .env; "
    f"(3) run `python -m scripts.init_db` to create '{settings.DB_NAME}' and apply migrations; "
    "(4) check pg_hba.conf allows local password logins."
)


def ensure_database_exists() -> None:
    """Create the target database if missing (needs CREATEDB permission)."""
    admin = create_engine(settings.database_url("postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as c:
            exists = c.execute(text("SELECT 1 FROM pg_database WHERE datname=:n"), {"n": settings.DB_NAME}).scalar()
            if not exists:
                c.execute(text(f'CREATE DATABASE "{settings.DB_NAME}"'))
                log.info("Created database %s", settings.DB_NAME)
    finally:
        admin.dispose()


def check_connection() -> None:
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
    except OperationalError as e:
        # never include credentials in the message
        raise RuntimeError(TROUBLESHOOTING + f" Driver said: {str(e.orig).strip()[:200]}") from None


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
