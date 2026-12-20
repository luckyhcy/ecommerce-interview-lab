import os

os.environ["AUTO_SEED"] = "false"
os.environ["OUTBOX_POLLER"] = "false"
os.environ["RABBIT_ENABLED"] = "0"
os.environ["DATABASE_URL"] = "sqlite://"

import fakeredis
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import Base, get_db
from app.main import app
from app.redis_client import get_redis


@pytest.fixture()
def ctx():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    session_factory = sessionmaker(bind=engine, expire_on_commit=False)
    redis = fakeredis.FakeRedis(decode_responses=True)

    def override_db():
        db = session_factory()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[get_redis] = lambda: redis
    with TestClient(app) as client:
        yield {"client": client, "Session": session_factory, "redis": redis}
    app.dependency_overrides.clear()
    engine.dispose()
