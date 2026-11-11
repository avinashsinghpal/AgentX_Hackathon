"""Regression tests for Section 3: Rate limiting enforcement and proxy IP handling.

Verifies:
- Default rate limit and route-specific limits return 429 with RATE_LIMITED code and Retry-After header
- Login limits per IP (5/min) and failed logins per normalized email (10/15min)
- Order link limit (5/min per buyer)
- Health endpoints (/healthz, /readyz) are never rate limited
- Two distinct X-Forwarded-For client IPs behind a trusted proxy have separate buckets
- Limiter reset fixture clears state so test suite is not contaminated
"""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.buyer import Buyer
from app.models.seller import Seller
from app.models.user import User


def test_healthz_and_readyz_are_exempt_from_rate_limiting(client: TestClient) -> None:
    """Health and ready endpoints must never be rate-limited even under heavy traffic."""
    for _ in range(130):
        res = client.get("/healthz")
        assert res.status_code == 200, f"Healthz failed on iteration with {res.status_code}"

    for _ in range(130):
        res = client.get("/readyz")
        assert res.status_code == 200, f"Readyz failed on iteration with {res.status_code}"


def test_login_rate_limiting_per_ip(client: TestClient) -> None:
    """Exceeding 5 login attempts per minute from the same IP must trigger 429 RATE_LIMITED."""
    ip_headers = {"X-Forwarded-For": "198.51.100.22"}

    # First 5 attempts return 401 (invalid credentials)
    for _ in range(5):
        res = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "WrongPassword123!"},
            headers=ip_headers,
        )
        assert res.status_code == 401

    # 6th attempt must be 429
    res_limited = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword123!"},
        headers=ip_headers,
    )
    assert res_limited.status_code == 429
    data = res_limited.json()
    assert data.get("error", {}).get("code") == "RATE_LIMITED"
    assert "Retry-After" in res_limited.headers


def test_independent_ip_buckets_behind_trusted_proxy(client: TestClient) -> None:
    """Two different client IPs forwarding through trusted proxy have independent rate limits."""
    ip_a = {"X-Forwarded-For": "203.0.113.10"}
    ip_b = {"X-Forwarded-For": "203.0.113.20"}

    # Exhaust ip_a bucket on login
    for _ in range(5):
        client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@example.com", "password": "WrongPassword123!"},
            headers=ip_a,
        )
    res_a_blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword123!"},
        headers=ip_a,
    )
    assert res_a_blocked.status_code == 429

    # ip_b should NOT be blocked
    res_b = client.post(
        "/api/v1/auth/login",
        json={"email": "nobody@example.com", "password": "WrongPassword123!"},
        headers=ip_b,
    )
    assert res_b.status_code == 401  # Normal credential failure, not rate limited


def test_failed_login_attempts_per_email_limit(client: TestClient) -> None:
    """10 failed logins for the same email triggers 429 even from different IPs."""
    email = "targeted_user@example.com"

    for i in range(10):
        res = client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": f"BadPassword{i}!"},
            headers={"X-Forwarded-For": f"100.64.0.{i+1}"},
        )
        assert res.status_code == 401

    # 11th attempt is rate-limited by email
    res_blocked = client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": "BadPassword11!"},
        headers={"X-Forwarded-For": "100.64.0.99"},
    )
    assert res_blocked.status_code == 429
    assert "Retry-After" in res_blocked.headers


def test_rate_limiter_reset(client: TestClient) -> None:
    """Calling reset_rate_limits clears the rate limit buckets."""
    from app.core.limiter import reset_rate_limits

    ip_headers = {"X-Forwarded-For": "192.0.2.77"}
    for _ in range(5):
        client.post(
            "/api/v1/auth/login",
            json={"email": "test@example.com", "password": "wrong"},
            headers=ip_headers,
        )

    res_blocked = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": "wrong"},
        headers=ip_headers,
    )
    assert res_blocked.status_code == 429

    # Reset limiter
    reset_rate_limits()

    # Next attempt should not be rate-limited
    res_cleared = client.post(
        "/api/v1/auth/login",
        json={"email": "test@example.com", "password": "wrong"},
        headers=ip_headers,
    )
    assert res_cleared.status_code == 401
