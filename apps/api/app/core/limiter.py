"""Centralized rate limiting, client IP proxy extraction, and failed login tracker."""

import time
from typing import Any

from fastapi import HTTPException, Request, Response, status
from fastapi.responses import JSONResponse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded

from app.core.config import settings


def get_client_ip(request: Request) -> str:
    """Extract real client IP, respecting trusted proxy forward headers."""
    peer_ip = request.client.host if request.client else "127.0.0.1"
    trusted_proxies = [
        ip.strip() for ip in settings.FORWARDED_ALLOW_IPS.split(",") if ip.strip()
    ]
    if "*" in trusted_proxies or peer_ip in trusted_proxies or peer_ip in ("testclient", "localhost"):
        xff = request.headers.get("x-forwarded-for")
        if xff:
            client_ip = xff.split(",")[0].strip()
            if client_ip:
                return client_ip
    return peer_ip


def get_user_or_ip(request: Request) -> str:
    """Key on authenticated user identity if available, falling back to client IP."""
    user_id = getattr(request.state, "user_id", None)
    if user_id:
        return f"user:{user_id}"
    # Check if user is set in request state
    user = getattr(request.state, "user", None)
    if user and hasattr(user, "id"):
        return f"user:{user.id}"
    return get_client_ip(request)


limiter = Limiter(
    key_func=get_client_ip,
    default_limits=[settings.RATE_LIMIT_DEFAULT],
    storage_uri=settings.RATE_LIMIT_STORAGE_URI,
    headers_enabled=False,
)


def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> Response:
    """Generate standardized error envelope with RATE_LIMITED code and Retry-After header."""
    request_id = getattr(request.state, "request_id", "unknown")
    response = JSONResponse(
        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
        content={
            "error": {
                "code": "RATE_LIMITED",
                "message": f"Rate limit exceeded: {exc.detail}",
                "request_id": request_id,
            }
        },
    )
    if hasattr(request.app.state, "limiter"):
        response = request.app.state.limiter._inject_headers(
            response, getattr(request.state, "view_rate_limit", None)
        )
    if "Retry-After" not in response.headers:
        response.headers["Retry-After"] = "60"
    return response


# In-memory failed login tracking: email -> list of attempt timestamps
_failed_logins: dict[str, list[float]] = {}
MAX_FAILED_LOGINS_PER_EMAIL = 10
FAILED_LOGIN_WINDOW_SECONDS = 15 * 60  # 15 minutes


def check_failed_login_limit(email: str) -> None:
    """Enforce max 10 failed login attempts per 15 minutes per normalized email."""
    norm_email = email.strip().lower()
    now = time.time()
    attempts = _failed_logins.get(norm_email, [])
    attempts = [t for t in attempts if now - t < FAILED_LOGIN_WINDOW_SECONDS]
    _failed_logins[norm_email] = attempts

    if len(attempts) >= MAX_FAILED_LOGINS_PER_EMAIL:
        retry_after = int(FAILED_LOGIN_WINDOW_SECONDS - (now - attempts[0]))
        if retry_after <= 0:
            retry_after = 60
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Too many failed login attempts for this email. Rate limit exceeded.",
            headers={"Retry-After": str(retry_after)},
        )


def record_failed_login(email: str) -> None:
    """Record a failed login attempt for a normalized email."""
    norm_email = email.strip().lower()
    now = time.time()
    attempts = _failed_logins.get(norm_email, [])
    attempts = [t for t in attempts if now - t < FAILED_LOGIN_WINDOW_SECONDS]
    attempts.append(now)
    _failed_logins[norm_email] = attempts


def clear_failed_logins(email: str) -> None:
    """Clear failed login attempts upon successful authentication."""
    norm_email = email.strip().lower()
    _failed_logins.pop(norm_email, None)


def reset_rate_limits() -> None:
    """Reset limiter storage and failed login attempts for test isolation."""
    global _failed_logins
    _failed_logins = {}
    try:
        limiter._storage.reset()
    except Exception:
        pass
