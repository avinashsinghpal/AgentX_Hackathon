from __future__ import annotations

from datetime import UTC, datetime, timedelta
import hashlib
import uuid
from starlette.testclient import TestClient

from app.core.config import settings
from app.db.base import Base
from app.models.user import User


def test_logout_revokes_session_server_side(client: TestClient) -> None:
    """Test that after logout, re-sending the old session cookie fails with 401."""
    reg = client.post(
        "/api/v1/auth/register/seller",
        json={
            "email": "revoke_test@store.com",
            "password": "Password123!",
            "full_name": "Revoke Test",
            "store_name": "Revoke Store",
        },
    )
    assert reg.status_code == 201
    token = reg.json()["token"]
    cookie = reg.cookies.get("sr_session") or token

    # Access protected endpoint with cookie -> 200 OK
    client.cookies.set("sr_session", cookie)
    res1 = client.get("/api/v1/auth/me")
    assert res1.status_code == 200

    # Logout
    csrf = reg.json().get("csrf_token") or ""
    client.cookies.set("sr_csrf", csrf)
    logout_res = client.post(
        "/api/v1/auth/logout",
        headers={"x-csrf-token": csrf},
    )
    assert logout_res.status_code == 200

    # Stolen/reused session cookie after logout MUST fail 401
    client.cookies.set("sr_session", cookie)
    res2 = client.get("/api/v1/auth/me")
    assert res2.status_code == 401, f"Expected 401 after logout, got {res2.status_code}"


def test_logout_all_revokes_all_sessions(client: TestClient) -> None:
    """Test that POST /api/v1/auth/logout-all revokes all sessions of that user."""
    # Register user
    reg = client.post(
        "/api/v1/auth/register/seller",
        json={
            "email": "logoutall@store.com",
            "password": "Password123!",
            "full_name": "Logout All",
            "store_name": "Logout All Store",
        },
    )
    assert reg.status_code == 201

    # Login 1 (Device A)
    login_a = client.post(
        "/api/v1/auth/login",
        json={"email": "logoutall@store.com", "password": "Password123!"},
    )
    assert login_a.status_code == 200
    token_a = login_a.cookies.get("sr_session") or login_a.json()["token"]
    csrf_a = login_a.json().get("csrf_token") or ""

    # Login 2 (Device B)
    login_b = client.post(
        "/api/v1/auth/login",
        json={"email": "logoutall@store.com", "password": "Password123!"},
    )
    assert login_b.status_code == 200
    token_b = login_b.cookies.get("sr_session") or login_b.json()["token"]

    # Verify both sessions work
    client.cookies.set("sr_session", token_a)
    assert client.get("/api/v1/auth/me").status_code == 200

    client.cookies.set("sr_session", token_b)
    assert client.get("/api/v1/auth/me").status_code == 200

    # Device A calls logout-all
    client.cookies.clear()
    res = client.post(
        "/api/v1/auth/logout-all",
        headers={
            "x-csrf-token": csrf_a,
            "Cookie": f"sr_session={token_a}; sr_csrf={csrf_a}",
        },
    )
    assert res.status_code == 200
    assert res.json().get("revoked_count", 0) >= 2

    # Now Device A fails 401
    client.cookies.clear()
    res_a = client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"sr_session={token_a}"},
    )
    assert res_a.status_code == 401

    # And Device B also fails 401
    res_b = client.get(
        "/api/v1/auth/me",
        headers={"Cookie": f"sr_session={token_b}"},
    )
    assert res_b.status_code == 401


def test_session_idle_timeout_fails(client: TestClient, db) -> None:
    """Test that idle session past 24 hours is rejected with 401."""
    from app.models.session import SessionModel

    login = client.post(
        "/api/v1/auth/register/seller",
        json={
            "email": "idle@store.com",
            "password": "Password123!",
            "full_name": "Idle User",
            "store_name": "Idle Store",
        },
    )
    token = login.cookies.get("sr_session") or login.json()["token"]
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

    # Advance last_seen_at to 25 hours ago
    session_row = db.query(SessionModel).filter(SessionModel.token_hash == token_hash).first()
    assert session_row is not None
    session_row.last_seen_at = datetime.now(UTC) - timedelta(hours=25)
    db.commit()

    client.cookies.set("sr_session", token)
    res = client.get("/api/v1/auth/me")
    assert res.status_code == 401, f"Expected 401 for idle session, got {res.status_code}"


def test_session_absolute_expiry_fails(client: TestClient, db) -> None:
    """Test that session past absolute expiry (7 days) is rejected with 401."""
    from app.models.session import SessionModel

    login = client.post(
        "/api/v1/auth/register/seller",
        json={
            "email": "absexp@store.com",
            "password": "Password123!",
            "full_name": "Expiry User",
            "store_name": "Expiry Store",
        },
    )
    token = login.cookies.get("sr_session") or login.json()["token"]
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

    # Advance created_at and expires_at to past
    session_row = db.query(SessionModel).filter(SessionModel.token_hash == token_hash).first()
    assert session_row is not None
    session_row.expires_at = datetime.now(UTC) - timedelta(seconds=10)
    db.commit()

    client.cookies.set("sr_session", token)
    res = client.get("/api/v1/auth/me")
    assert res.status_code == 401


def test_stolen_token_hash_cannot_authenticate(client: TestClient, db) -> None:
    """Test that inserting a fabricated token_hash cannot authenticate without preimage."""
    from app.models.session import SessionModel

    user = User(
        email="preimage@store.com",
        password_hash="fake",
        role="seller",
        full_name="Preimage",
        is_active=True,
    )
    db.add(user)
    db.flush()

    fake_token = "fabricated_token_value_without_matching_hash"
    fabricated_hash = hashlib.sha256(b"some_secret_preimage_attacker_does_not_have").hexdigest()

    session_row = SessionModel(
        id=str(uuid.uuid4()),
        user_id=user.id,
        token_hash=fabricated_hash,
        created_at=datetime.now(UTC),
        last_seen_at=datetime.now(UTC),
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db.add(session_row)
    db.commit()

    client.cookies.set("sr_session", fake_token)
    res = client.get("/api/v1/auth/me")
    assert res.status_code == 401
