import logging
from collections.abc import Generator
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.config import settings

logger = logging.getLogger(__name__)


def engine_connect_args(database_url: str) -> dict:
    if database_url.startswith("sqlite"):
        return {"check_same_thread": False}
    if database_url.startswith("postgresql"):
        # Avoid psycopg3 stale server-side plans after schema/data churn in tests/migrations.
        return {"prepare_threshold": None}
    return {}


engine = create_engine(
    settings.database_url,
    connect_args=engine_connect_args(settings.database_url),
)


@event.listens_for(engine, "connect")
def _sqlite_pragmas(dbapi_connection, connection_record):
    if settings.database_url.startswith("sqlite"):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    """SQLite dev/tests only — production schema is applied via Alembic."""
    from app.models.booking import demo_receipt_age_index

    if settings.database_url.startswith("sqlite"):
        Base.metadata.create_all(bind=engine)
        # create_all skips indexes on tables that already exist.
        demo_receipt_age_index.create(bind=engine, checkfirst=True)


def prepare_storage() -> None:
    """Create the SQLite catalogue, or migrate a Postgres database before serving.

    A free Render web service has no persistent disk. SQLite disappears on restart.
    Postgres pointed at by NAVIBOAT_DATABASE_URL keeps offers and bookings.
    """
    if settings.database_url.startswith("sqlite"):
        if settings.environment == "production":
            logger.warning(
                "NaviBoat is using SQLite. A free web service disk is ephemeral: "
                "offers and bookings disappear when the process restarts. "
                "Set NAVIBOAT_DATABASE_URL to a Postgres database to keep them."
            )
        init_db()
        return
    from alembic import command
    from alembic.config import Config

    config = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    command.upgrade(config, "head")
