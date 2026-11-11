from collections.abc import Callable, Generator
from datetime import UTC, datetime
import hashlib
from typing import Annotated

from fastapi import Cookie, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import (
    decode_session_token,
    verify_csrf_token,
    verify_session_csrf_token,
)
from app.db.session import SessionLocal
from app.models.buyer import Buyer
from app.models.seller import Seller
from app.models.session import SessionModel
from app.models.user import User


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


DbSession = Annotated[Session, Depends(get_db)]


def get_token_from_request(
    request: Request,
    sr_session: str | None = None,
    authorization: str | None = None,
) -> str | None:
    """Extract session token from Authorization header or HTTP-only cookie."""
    auth_header = authorization if isinstance(authorization, str) else request.headers.get("authorization")
    if auth_header and auth_header.startswith("Bearer "):
        return auth_header.removeprefix("Bearer ").strip()
    cookie_val = sr_session if isinstance(sr_session, str) else request.cookies.get("sr_session")
    if cookie_val:
        return cookie_val
    return None


def get_current_user(
    request: Request,
    db: DbSession,
    sr_session: str | None = Cookie(None),
    authorization: str | None = Header(None),
) -> User:
    # CSRF enforcement:
    # Requests authenticated via ambient cookie credentials (sr_session) must supply
    # a matching X-CSRF-Token header bound via HMAC to the session identifier on all
    # mutating HTTP methods (POST, PUT, PATCH, DELETE).
    # Exemptions:
    # 1. Safe HTTP methods (GET, HEAD, OPTIONS)
    # 2. Authorization: Bearer header authentication (non-ambient browser credentials)
    # 3. Unauthenticated endpoints (login, register) which do not require get_current_user
    is_cookie_auth = (not (authorization and authorization.startswith("Bearer "))) and bool(sr_session)
    if is_cookie_auth and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        cookie_csrf = request.cookies.get("sr_csrf")
        header_csrf = request.headers.get("x-csrf-token")
        if not sr_session or not verify_session_csrf_token(sr_session, cookie_csrf, header_csrf):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF token validation failed or missing.",
                headers={"X-Error-Code": "CSRF_FAILED"},
            )

    token = get_token_from_request(request, sr_session, authorization)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please sign in.",
        )

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    session = db.query(SessionModel).filter(SessionModel.token_hash == token_hash).first()
    if not session:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid. Please sign in again.",
        )

    if session.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session has been revoked. Please sign in again.",
        )

    now = datetime.now(UTC)

    # Absolute expiry check (7 days default)
    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please sign in again.",
        )

    # Idle timeout check (24 hours default)
    last_seen = session.last_seen_at
    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=UTC)
    if (now - last_seen).total_seconds() > settings.SESSION_IDLE_TIMEOUT_SECONDS:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired due to inactivity. Please sign in again.",
        )

    # Throttled write: update last_seen_at at most once every 60 seconds per session
    if (now - last_seen).total_seconds() >= 60:
        session.last_seen_at = now
        db.commit()

    user = db.query(User).filter(User.id == session.user_id, User.is_active.is_(True)).first()
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or no longer exists.",
        )

    return user


def get_optional_current_user(
    request: Request,
    db: DbSession,
    sr_session: str | None = Cookie(None),
    authorization: str | None = Header(None),
) -> User | None:
    is_cookie_auth = (
        not (authorization and isinstance(authorization, str) and authorization.startswith("Bearer "))
    ) and bool(sr_session)
    if is_cookie_auth and request.method in ("POST", "PUT", "PATCH", "DELETE"):
        cookie_csrf = request.cookies.get("sr_csrf")
        header_csrf = request.headers.get("x-csrf-token")
        if not sr_session or not verify_session_csrf_token(sr_session, cookie_csrf, header_csrf):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="CSRF token validation failed or missing.",
                headers={"X-Error-Code": "CSRF_FAILED"},
            )

    token = get_token_from_request(request, sr_session, authorization)
    if not token:
        return None

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    session = db.query(SessionModel).filter(SessionModel.token_hash == token_hash).first()
    if not session or session.revoked_at is not None:
        return None

    now = datetime.now(UTC)

    expires_at = session.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < now:
        return None

    last_seen = session.last_seen_at
    if last_seen.tzinfo is None:
        last_seen = last_seen.replace(tzinfo=UTC)
    if (now - last_seen).total_seconds() > settings.SESSION_IDLE_TIMEOUT_SECONDS:
        return None

    if (now - last_seen).total_seconds() >= 60:
        session.last_seen_at = now
        db.commit()

    return db.query(User).filter(User.id == session.user_id, User.is_active.is_(True)).first()


CurrentUser = Annotated[User, Depends(get_current_user)]
OptionalCurrentUser = Annotated[User | None, Depends(get_optional_current_user)]


def require_role(allowed_role: str) -> Callable[[User], User]:
    def role_checker(current_user: CurrentUser) -> User:
        if current_user.role != allowed_role:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Access denied. Requires {allowed_role} account privileges.",
            )
        return current_user

    return role_checker


def get_current_seller(
    current_user: Annotated[User, Depends(require_role("seller"))],
    db: DbSession,
) -> Seller:
    seller = db.query(Seller).filter(Seller.user_id == current_user.id).first()
    if not seller:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Seller profile not initialized.",
        )
    return seller


CurrentSeller = Annotated[Seller, Depends(get_current_seller)]


def get_current_buyer(
    current_user: Annotated[User, Depends(require_role("buyer"))],
    db: DbSession,
) -> Buyer:
    buyer = db.query(Buyer).filter(Buyer.user_id == current_user.id).first()
    if not buyer:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Buyer profile not initialized.",
        )
    return buyer


CurrentBuyer = Annotated[Buyer, Depends(get_current_buyer)]


def verify_csrf(
    request: Request,
    sr_csrf: str | None = Cookie(None),
    x_csrf_token: str | None = Header(None),
) -> None:
    """Enforce CSRF protection on state-changing requests using cookie-to-header double-submit verification."""
    if request.method in ("GET", "HEAD", "OPTIONS"):
        return

    # If authentication is provided via Bearer token in header, CSRF can be safely bypassed
    auth_header = request.headers.get("authorization")
    if auth_header and auth_header.startswith("Bearer "):
        return

    # For browser cookie sessions, verify CSRF token
    if not verify_csrf_token(sr_csrf, x_csrf_token):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid or missing CSRF token.",
        )
