from datetime import UTC, datetime, timedelta
import hashlib
import secrets
from typing import Any, Literal
import uuid

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app.api.deps import CurrentUser, DbSession, OptionalCurrentUser, get_token_from_request
from app.core.config import settings
from app.demo.dataset.personas import DEMO_BUYERS, DEMO_SELLERS, list_demo_personas
from app.demo.library import is_demo_mode_active
from app.core.limiter import (
    check_failed_login_limit,
    clear_failed_logins,
    get_client_ip,
    limiter,
    record_failed_login,
)
from app.core.security import (
    generate_session_csrf_token,
    hash_password,
    verify_password,
)
from app.models.buyer import Buyer
from app.models.seller import Seller, SellerOperations
from app.models.session import SessionModel
from app.models.user import User
from app.schemas.auth import (
    AuthResponse,
    BuyerRegisterRequest,
    LoginRequest,
    SellerRegisterRequest,
    UserResponse,
)
from app.services.audit import AuditLogService

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _create_user_session(
    db: Session,
    response: Response,
    user_id: str,
    ip: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, str]:
    """Generate an opaque random session token, persist its SHA-256 hash in DB, and set cookies."""
    raw_token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
    now = datetime.now(UTC)
    expires_at = now + timedelta(seconds=settings.SESSION_ABSOLUTE_LIFETIME_SECONDS)

    session_row = SessionModel(
        id=str(uuid.uuid4()),
        user_id=user_id,
        token_hash=token_hash,
        created_at=now,
        last_seen_at=now,
        expires_at=expires_at,
        revoked_at=None,
        user_agent=user_agent[:512] if user_agent else None,
        ip=ip[:64] if ip else None,
    )
    db.add(session_row)
    db.commit()

    csrf_token = generate_session_csrf_token(raw_token)
    is_prod = settings.ENV == "production"

    response.set_cookie(
        key="sr_session",
        value=raw_token,
        httponly=True,
        samesite="lax",
        secure=is_prod,
        max_age=settings.SESSION_ABSOLUTE_LIFETIME_SECONDS,
        path="/",
    )
    response.set_cookie(
        key="sr_csrf",
        value=csrf_token,
        httponly=False,  # Readable by frontend for X-CSRF-Token header
        samesite="lax",
        secure=is_prod,
        max_age=settings.SESSION_ABSOLUTE_LIFETIME_SECONDS,
        path="/",
    )
    return raw_token, csrf_token


def _clear_auth_cookies(response: Response) -> None:
    response.delete_cookie(key="sr_session", path="/")
    response.delete_cookie(key="sr_csrf", path="/")


@router.post("/register/seller", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(settings.RATE_LIMIT_REGISTER_IP)
def register_seller(
    request: Request,
    data: SellerRegisterRequest,
    db: DbSession,
    response: Response,
) -> AuthResponse:
    existing_user = db.query(User).filter(User.email == data.email.lower().strip()).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    user = User(
        email=data.email.lower().strip(),
        password_hash=hash_password(data.password),
        role="seller",
        full_name=data.full_name.strip(),
        phone=data.phone.strip() if data.phone else None,
        is_active=True,
    )
    db.add(user)
    db.flush()

    seller = Seller(
        user_id=user.id,
        store_name=data.store_name.strip(),
        store_url=data.store_url.strip() if data.store_url else None,
        currency="INR",
        status="onboarding",
        onboarding_step=1,
    )
    db.add(seller)
    db.flush()

    ops = SellerOperations(
        seller_id=seller.id,
        warehouse_pincodes=[],
        serviceable_pincodes=["*"],
        courier_partners=["Delhivery", "Bluedart", "Shadowfax"],
        cod_enabled=True,
        support_email=user.email,
        support_phone=user.phone,
    )
    db.add(ops)
    db.commit()
    db.refresh(user)

    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    session_token, csrf_token = _create_user_session(db, response, user.id, ip=client_ip, user_agent=user_agent)

    return AuthResponse(
        user=UserResponse.model_validate(user),
        redirect_uri="/seller/onboarding",
        csrf_token=csrf_token,
        token=session_token,
        tenant_info={
            "seller_id": seller.id,
            "store_name": seller.store_name,
            "status": seller.status,
        },
    )


@router.post("/register/buyer", response_model=AuthResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit(settings.RATE_LIMIT_REGISTER_IP)
def register_buyer(
    request: Request,
    data: BuyerRegisterRequest,
    db: DbSession,
    response: Response,
) -> AuthResponse:
    existing_user = db.query(User).filter(User.email == data.email.lower().strip()).first()
    if existing_user:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        )

    user = User(
        email=data.email.lower().strip(),
        password_hash=hash_password(data.password),
        role="buyer",
        full_name=data.full_name.strip(),
        phone=data.phone.strip() if data.phone else None,
        is_active=True,
    )
    db.add(user)
    db.flush()

    buyer = Buyer(
        user_id=user.id,
        phone=user.phone,
    )
    db.add(buyer)
    db.commit()
    db.refresh(user)

    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    session_token, csrf_token = _create_user_session(db, response, user.id, ip=client_ip, user_agent=user_agent)

    return AuthResponse(
        user=UserResponse.model_validate(user),
        redirect_uri="/buyer",
        csrf_token=csrf_token,
        token=session_token,
        tenant_info={"buyer_id": buyer.id},
    )


@router.post("/login", response_model=AuthResponse)
@limiter.limit(settings.RATE_LIMIT_LOGIN_IP)
def login(
    request: Request,
    data: LoginRequest,
    db: DbSession,
    response: Response,
) -> AuthResponse:
    check_failed_login_limit(data.email)
    user = db.query(User).filter(User.email == data.email.lower().strip()).first()
    if not user or not verify_password(data.password, user.password_hash):
        record_failed_login(data.email)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="This account has been disabled.",
        )

    clear_failed_logins(data.email)

    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    session_token, csrf_token = _create_user_session(db, response, user.id, ip=client_ip, user_agent=user_agent)

    tenant_info = {}
    if user.role == "seller":
        seller = db.query(Seller).filter(Seller.user_id == user.id).first()
        if seller:
            tenant_info = {
                "seller_id": seller.id,
                "store_name": seller.store_name,
                "status": seller.status,
            }
            redirect_uri = (
                "/seller/dashboard" if seller.status == "active" else "/seller/onboarding"
            )
        else:
            redirect_uri = "/seller/onboarding"
    else:
        buyer = db.query(Buyer).filter(Buyer.user_id == user.id).first()
        if buyer:
            tenant_info = {"buyer_id": buyer.id}
        redirect_uri = "/buyer"

    return AuthResponse(
        user=UserResponse.model_validate(user),
        redirect_uri=redirect_uri,
        csrf_token=csrf_token,
        token=session_token,
        tenant_info=tenant_info,
    )


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    db: DbSession,
    current_user: OptionalCurrentUser,
) -> dict[str, Any]:
    token = get_token_from_request(request)
    if token:
        token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
        session_row = db.query(SessionModel).filter(SessionModel.token_hash == token_hash).first()
        if session_row and session_row.revoked_at is None:
            session_row.revoked_at = datetime.now(UTC)
            db.commit()
            actor_role = current_user.role if current_user else "user"
            actor_id = current_user.id if current_user else session_row.user_id
            seller_id = (
                current_user.seller.id
                if current_user and getattr(current_user, "seller", None)
                else None
            )
            AuditLogService.log_action(
                db=db,
                action="auth.logout",
                actor_role=actor_role,
                actor_id=actor_id,
                seller_id=seller_id,
                payload={"session_id": session_row.id},
            )
    _clear_auth_cookies(response)
    return {"success": True, "message": "Signed out successfully."}


@router.post("/logout-all")
def logout_all(
    request: Request,
    response: Response,
    current_user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    active_sessions = (
        db.query(SessionModel)
        .filter(
            SessionModel.user_id == current_user.id,
            SessionModel.revoked_at.is_(None),
            SessionModel.expires_at > now,
        )
        .all()
    )
    revoked_count = len(active_sessions)
    for s in active_sessions:
        s.revoked_at = now
    db.commit()

    seller_id = (
        current_user.seller.id
        if current_user and getattr(current_user, "seller", None)
        else None
    )
    AuditLogService.log_action(
        db=db,
        action="auth.logout_all",
        actor_role=current_user.role,
        actor_id=current_user.id,
        seller_id=seller_id,
        payload={"revoked_count": revoked_count},
    )

    _clear_auth_cookies(response)
    return {
        "success": True,
        "message": f"Signed out of {revoked_count} active session(s).",
        "revoked_count": revoked_count,
    }


@router.post("/refresh")
def refresh_session(
    request: Request,
    response: Response,
    db: DbSession,
) -> dict[str, str]:
    token = get_token_from_request(request)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid.",
        )
    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    session_row = db.query(SessionModel).filter(SessionModel.token_hash == token_hash).first()
    if not session_row or session_row.revoked_at is not None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid.",
        )
    now = datetime.now(UTC)
    expires_at = session_row.expires_at
    if expires_at.tzinfo is None:
        expires_at = expires_at.replace(tzinfo=UTC)
    if expires_at < now:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired.",
        )
    new_csrf = generate_session_csrf_token(token)
    response.set_cookie(
        key="sr_csrf",
        value=new_csrf,
        httponly=False,
        samesite="lax",
        secure=settings.ENV == "production",
        max_age=settings.SESSION_ABSOLUTE_LIFETIME_SECONDS,
        path="/",
    )
    return {"status": "ok", "csrf_token": new_csrf}


@router.get("/me")
def get_current_user_profile(
    current_user: CurrentUser,
    db: DbSession,
) -> dict[str, Any]:
    profile: dict[str, Any] = {
        "user": UserResponse.model_validate(current_user).model_dump(),
    }
    if current_user.role == "seller":
        seller = db.query(Seller).filter(Seller.user_id == current_user.id).first()
        if seller:
            profile["seller"] = {
                "id": seller.id,
                "store_name": seller.store_name,
                "status": seller.status,
                "onboarding_step": seller.onboarding_step,
                "currency": seller.currency,
            }
    elif current_user.role == "buyer":
        buyer = db.query(Buyer).filter(Buyer.user_id == current_user.id).first()
        if buyer:
            profile["buyer"] = {
                "id": buyer.id,
                "phone": buyer.phone,
                "preferred_language": getattr(buyer, "preferred_language", "en"),
                "default_shipping_address": buyer.default_shipping_address,
            }
    return profile


class DemoLoginRequest(BaseModel):
    email: str
    role: Literal["buyer", "seller"]


@router.get("/mode")
def get_auth_mode() -> dict[str, Any]:
    active = is_demo_mode_active()
    return {
        "demo_mode": active,
        "llm_provider": settings.LLM_PROVIDER if active else "live",
    }


@router.get("/demo-personas")
def get_demo_personas(db: DbSession) -> dict[str, Any]:
    if not is_demo_mode_active():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demo mode is disabled.",
        )

    catalog = list_demo_personas()
    seller_by_email = {
        u.email.lower(): s
        for u, s in db.query(User, Seller).join(Seller, Seller.user_id == User.id).all()
    }
    buyer_by_email = {
        u.email.lower(): b
        for u, b in db.query(User, Buyer).join(Buyer, Buyer.user_id == User.id).all()
    }

    sellers_out: list[dict[str, Any]] = []
    for item in catalog["sellers"]:
        s_row = seller_by_email.get(item["email"].lower())
        if s_row is None:
            continue
        sellers_out.append(
            {
                **item,
                "seller_id": s_row.id,
                "status": s_row.status,
                "onboarding_step": s_row.onboarding_step,
            }
        )

    buyers_out: list[dict[str, Any]] = []
    for item in catalog["buyers"]:
        b_row = buyer_by_email.get(item["email"].lower())
        if b_row is None:
            continue
        buyers_out.append(
            {
                **item,
                "buyer_id": b_row.id,
                "preferred_language": getattr(b_row, "preferred_language", item["preferred_language"]),
            }
        )

    return {
        "demo_mode": True,
        "sellers": sellers_out,
        "buyers": buyers_out,
    }


@router.post("/demo-login", response_model=AuthResponse)
@limiter.limit(settings.RATE_LIMIT_LOGIN_IP)
def demo_login(
    request: Request,
    data: DemoLoginRequest,
    db: DbSession,
    response: Response,
) -> AuthResponse:
    if not is_demo_mode_active():
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demo login is disabled outside demo mode.",
        )

    normalized_email = data.email.lower().strip()
    allowed_emails = (
        {b.email.lower() for b in DEMO_BUYERS}
        if data.role == "buyer"
        else {s.email.lower() for s in DEMO_SELLERS}
    )
    if normalized_email not in allowed_emails:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Requested account is not an approved demo persona.",
        )

    user = (
        db.query(User)
        .filter(User.email == normalized_email, User.role == data.role)
        .first()
    )
    if not user or not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Demo account is not seeded in the database.",
        )

    client_ip = get_client_ip(request)
    user_agent = request.headers.get("user-agent")
    session_token, csrf_token = _create_user_session(
        db, response, user.id, ip=client_ip, user_agent=user_agent
    )

    tenant_info: dict[str, Any] = {}
    seller_id: str | None = None
    if user.role == "seller":
        seller = db.query(Seller).filter(Seller.user_id == user.id).first()
        if seller:
            seller_id = seller.id
            tenant_info = {
                "seller_id": seller.id,
                "store_name": seller.store_name,
                "status": seller.status,
            }
            redirect_uri = (
                "/seller/dashboard" if seller.status == "active" else "/seller/onboarding"
            )
        else:
            redirect_uri = "/seller/onboarding"
    else:
        buyer = db.query(Buyer).filter(Buyer.user_id == user.id).first()
        if buyer:
            tenant_info = {"buyer_id": buyer.id}
        redirect_uri = "/buyer"

    AuditLogService.log_action(
        db=db,
        action="auth.demo_login",
        actor_role=user.role,
        actor_id=user.id,
        seller_id=seller_id,
        payload={"email": user.email, "role": user.role},
    )

    return AuthResponse(
        user=UserResponse.model_validate(user),
        redirect_uri=redirect_uri,
        csrf_token=csrf_token,
        token=session_token,
        tenant_info=tenant_info,
    )
