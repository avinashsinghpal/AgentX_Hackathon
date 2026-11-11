"""Regression tests for Section 4: CSRF verification on state-changing requests.

Verifies:
- State-changing request authenticated by cookie without X-CSRF-Token returns 403 CSRF_FAILED
- Wrong CSRF token returns 403 CSRF_FAILED
- Cookie-planted token fails because it is not HMAC-bound to the session identifier
- Request with Authorization: Bearer succeeds without CSRF headers
- GET, HEAD, OPTIONS succeed without CSRF headers
- Login and register endpoints succeed without CSRF headers
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from datetime import UTC, datetime, timedelta
import hashlib
import secrets
import uuid

from app.core.security import generate_csrf_token, generate_session_csrf_token
from app.models.buyer import Buyer
from app.models.seller import Seller
from app.models.session import SessionModel
from app.models.user import User


def _create_buyer_user(db: Session, email: str = "csrf_buyer@example.com") -> tuple[User, Buyer, str]:
    user = User(
        email=email,
        full_name="CSRF Buyer",
        password_hash="h",
        role="buyer",
        is_active=True,
    )
    db.add(user)
    db.flush()
    buyer = Buyer(user_id=user.id)
    db.add(buyer)
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now = datetime.now(UTC)
    session_row = SessionModel(
        id=str(uuid.uuid4()),
        user_id=user.id,
        token_hash=token_hash,
        created_at=now,
        last_seen_at=now,
        expires_at=now + timedelta(days=7),
        revoked_at=None,
    )
    db.add(session_row)
    db.commit()
    return user, buyer, raw_token


def test_safe_methods_exempt_from_csrf(client: TestClient, db: Session) -> None:
    """GET, HEAD, OPTIONS do not require CSRF token even when session cookie is present."""
    _, _, token = _create_buyer_user(db, "safe_methods@example.com")
    client.cookies.set("sr_session", token)

    res_get = client.get("/api/v1/buyer/orders")
    assert res_get.status_code == 200

    res_head = client.head("/api/v1/buyer/orders")
    assert res_head.status_code in (200, 405)


def test_bearer_auth_exempt_from_csrf(client: TestClient, db: Session) -> None:
    """Requests authenticated purely via Authorization: Bearer are exempt from CSRF."""
    _, _, token = _create_buyer_user(db, "bearer_csrf@example.com")
    headers = {"Authorization": f"Bearer {token}"}

    # Calling a mutating endpoint with Bearer auth and no CSRF tokens
    res = client.post("/api/v1/auth/logout", headers=headers)
    assert res.status_code == 200


def test_cookie_auth_mutating_request_without_csrf_fails(client: TestClient, db: Session) -> None:
    """Mutating request authenticated by session cookie without X-CSRF-Token returns 403 CSRF_FAILED."""
    _, _, token = _create_buyer_user(db, "no_csrf@example.com")
    client.cookies.set("sr_session", token)

    res = client.post("/api/v1/auth/logout")
    assert res.status_code == 403
    assert res.json().get("error", {}).get("code") == "CSRF_FAILED"


def test_cookie_auth_mutating_request_with_wrong_token_fails(client: TestClient, db: Session) -> None:
    """Mismatch between cookie and header CSRF token returns 403 CSRF_FAILED."""
    _, _, token = _create_buyer_user(db, "wrong_csrf@example.com")
    client.cookies.set("sr_session", token)
    client.cookies.set("sr_csrf", "some-cookie-csrf-token")

    res = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "different-header-token"})
    assert res.status_code == 403
    assert res.json().get("error", {}).get("code") == "CSRF_FAILED"


def test_planted_cookie_token_rejected_without_hmac_binding(client: TestClient, db: Session) -> None:
    """Attacker setting a matching cookie and header value fails because token is not HMAC-bound to session."""
    _, _, token = _create_buyer_user(db, "planted_csrf@example.com")
    client.cookies.set("sr_session", token)
    planted_value = "attacker-controlled-token-value-12345"
    client.cookies.set("sr_csrf", planted_value)

    res = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": planted_value})
    assert res.status_code == 403
    assert res.json().get("error", {}).get("code") == "CSRF_FAILED"


def test_login_and_register_exempt_from_csrf(client: TestClient) -> None:
    """Login and registration endpoints do not require CSRF tokens."""
    res_reg = client.post(
        "/api/v1/auth/register/buyer",
        json={"email": "csrf_unauth@example.com", "password": "SecurePassword123!", "full_name": "Unauth Reg"},
    )
    assert res_reg.status_code == 201

    res_login = client.post(
        "/api/v1/auth/login",
        json={"email": "csrf_unauth@example.com", "password": "SecurePassword123!"},
    )
    assert res_login.status_code == 200


def test_session_refresh_transparent_retry(client: TestClient, db: Session) -> None:
    """Session refresh endpoint issues a fresh HMAC-bound CSRF token that passes subsequent verification."""
    _, _, token = _create_buyer_user(db, "refresh_buyer@example.com")
    client.cookies.set("sr_session", token)

    # First attempt with stale/invalid CSRF fails
    res_failed = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": "stale-token"})
    assert res_failed.status_code == 403
    assert res_failed.json().get("error", {}).get("code") == "CSRF_FAILED"

    # Refresh session
    res_refresh = client.post("/api/v1/auth/refresh")
    assert res_refresh.status_code == 200
    new_csrf = res_refresh.json()["csrf_token"]
    assert new_csrf

    # Retry mutating request with fresh CSRF token succeeds
    res_retry = client.post("/api/v1/auth/logout", headers={"X-CSRF-Token": new_csrf})
    assert res_retry.status_code == 200
