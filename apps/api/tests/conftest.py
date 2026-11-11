# ruff: noqa: E402 - app imports must happen after the environment is configured.
import os
from collections.abc import Generator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

# Ensure test settings before importing app.  SQLite in-memory is the default so
# the suite runs without external services.  Set TEST_DATABASE_URL (for example
# postgresql+psycopg://user:pass@localhost:5432/sellerresolve_test) to run the
# same suite against PostgreSQL; that database is dropped and recreated.
TEST_DATABASE_URL = os.environ.get("TEST_DATABASE_URL", "sqlite:///:memory:")
os.environ["ENV"] = "testing"
os.environ["SECRET_KEY"] = "test-secret-key-32-chars-minimum-abcdef123456"
os.environ["DATABASE_URL"] = TEST_DATABASE_URL

from app.api.deps import get_db
from app.core.config import settings

settings.DEMO_MODE = True
settings.SEED_DEMO = True
from app.core.security import create_session_token, generate_session_csrf_token
from app.db.base import Base
from app.db.session import build_engine
from app.main import app
from app.models.session import SessionModel
import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

test_engine = build_engine(TEST_DATABASE_URL)
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)


@pytest.fixture(scope="session", autouse=True)
def setup_test_db() -> Generator[None, None, None]:
    import app.models  # noqa: F401

    Base.metadata.drop_all(bind=test_engine)
    Base.metadata.create_all(bind=test_engine)
    yield
    Base.metadata.drop_all(bind=test_engine)


@pytest.fixture
def db() -> Generator[Session, None, None]:
    connection = test_engine.connect()
    transaction = connection.begin()
    session = TestingSessionLocal(bind=connection)

    yield session

    session.close()
    transaction.rollback()
    connection.close()


@pytest.fixture
def client(db: Session) -> Generator[TestClient, None, None]:
    def override_get_db() -> Generator[Session, None, None]:
        yield db

    app.dependency_overrides[get_db] = override_get_db
    with TestClient(app) as test_client:
        yield test_client
    app.dependency_overrides.clear()


@pytest.fixture
def auth_headers_for_user(db: Session) -> Any:
    def _create_headers(user_id: str, role: str) -> dict[str, str]:
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        now = datetime.now(UTC)
        session_row = SessionModel(
            id=str(uuid.uuid4()),
            user_id=user_id,
            token_hash=token_hash,
            created_at=now,
            last_seen_at=now,
            expires_at=now + timedelta(days=7),
            revoked_at=None,
        )
        db.add(session_row)
        db.commit()

        csrf = generate_session_csrf_token(raw_token)
        return {
            "Authorization": f"Bearer {raw_token}",
            "X-CSRF-Token": csrf,
            "Cookie": f"sr_session={raw_token}; sr_csrf={csrf}",
        }

    return _create_headers


@pytest.fixture(autouse=True)
def reset_rate_limit_state() -> Generator[None, None, None]:
    from app.core.limiter import reset_rate_limits

    reset_rate_limits()
    yield
    reset_rate_limits()
