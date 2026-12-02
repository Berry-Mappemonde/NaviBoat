import os

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("NAVIBOAT_DATABASE_URL", "sqlite://")

from app.database import Base, get_db
from app.main import app
from app.seed.run_seed import (
    _seed_atlantic_hop_voyage,
    _seed_berry_voyage,
    _seed_med_hop_voyage,
    _seed_ports,
    _seed_sample_offers,
    _seed_tariff,
)


def _test_engine():
    db_url = os.environ["NAVIBOAT_DATABASE_URL"]
    if db_url.startswith("sqlite"):
        return create_engine(
            db_url,
            connect_args={"check_same_thread": False},
            poolclass=StaticPool,
        )
    return create_engine(db_url)


@pytest.fixture()
def db_session():
    engine = _test_engine()
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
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
        Base.metadata.drop_all(bind=engine)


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