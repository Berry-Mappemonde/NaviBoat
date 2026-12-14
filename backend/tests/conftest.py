import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import NullPool, StaticPool

os.environ.setdefault("NAVIBOAT_DATABASE_URL", "sqlite://")

from app.database import Base, engine_connect_args, get_db
from app.main import app
from app.seed.run_seed import (
    _seed_atlantic_hop_voyage,
    _seed_berry_voyage,
    _seed_med_hop_voyage,
    _seed_ports,
    _seed_sample_offers,
    _seed_tariff,
)


def _is_postgres(db_url: str) -> bool:
    return db_url.startswith("postgresql")


def _test_engine():
    db_url = os.environ["NAVIBOAT_DATABASE_URL"]
    if db_url.startswith("sqlite"):
        return create_engine(
            db_url,
            connect_args=engine_connect_args(db_url),
            poolclass=StaticPool,
        )
    return create_engine(
        db_url,
        connect_args=engine_connect_args(db_url),
        poolclass=NullPool,
    )


def _reset_database(engine) -> None:
    db_url = str(engine.url)
    if _is_postgres(db_url):
        names = ", ".join(f'"{table.name}"' for table in Base.metadata.sorted_tables)
        if names:
            with engine.begin() as conn:
                conn.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
    else:
        Base.metadata.drop_all(bind=engine)


@pytest.fixture()
def db_session():
    engine = _test_engine()
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    db_url = str(engine.url)
    # PostgreSQL schema (incl. CHECK constraints) comes from Alembic in CI/local PG runs.
    if not _is_postgres(db_url):
        Base.metadata.create_all(bind=engine)
    db = TestingSessionLocal()
    _seed_tariff(db)
    _seed_ports(db)
    _seed_berry_voyage(db)
    _seed_atlantic_hop_voyage(db)
    _seed_med_hop_voyage(db)
    _seed_sample_offers(db)
    try:
        yield db
    finally:
        db.close()
        _reset_database(engine)
        if _is_postgres(str(engine.url)):
            engine.dispose()


@pytest.fixture(autouse=True)
def _reset_otari_welcome_credit():
    from app.api.routes import agent_llm

    agent_llm.reset_welcome_credit()
    yield
    agent_llm.reset_welcome_credit()


@pytest.fixture()
def client(db_session):
    def _override():
        try:
            yield db_session
        finally:
            pass

    app.dependency_overrides[get_db] = _override
    with TestClient(app) as c:
        yield c
    app.dependency_overrides.clear()
