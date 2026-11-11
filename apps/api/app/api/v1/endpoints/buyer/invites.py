from datetime import UTC, datetime
import hashlib

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import or_, update

from app.api.deps import CurrentBuyer, DbSession
from app.core.config import settings
from app.core.limiter import limiter
from app.models.buyer import Buyer
from app.models.order import Order
from app.models.seller import Seller, SellerCustomerLink
from app.schemas.buyer import InviteAcceptResponse, InviteInfoResponse
from app.services.audit import AuditLogService

router = APIRouter(prefix="/invites", tags=["Customer Invites"])


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


@router.get("/{token}", response_model=InviteInfoResponse)
@limiter.limit(settings.RATE_LIMIT_INVITE)
def get_invite_details(
    request: Request,
    token: str,
    db: DbSession,
) -> InviteInfoResponse:
    token_hash = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
    link = (
        db.query(SellerCustomerLink)
        .filter(SellerCustomerLink.invite_token_hash == token_hash)
        .first()
    )

    if not link:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation link is invalid or does not exist.",
        )

    seller = db.query(Seller).filter(Seller.id == link.seller_id).first()
    seller_name = seller.store_name if seller else "SellerResolve Merchant"

    # If already linked to a buyer, get email
    customer_email = None
    if link.buyer_id:
        buyer = db.query(Buyer).filter(Buyer.id == link.buyer_id).first()
        if buyer and buyer.user:
            customer_email = buyer.user.email

    now = datetime.now(UTC)
    if link.expires_at and ensure_utc(link.expires_at) < now:
        return InviteInfoResponse(
            valid=False,
            invite_token=token,
            seller_name=seller_name,
            seller_id=link.seller_id,
            customer_email=customer_email,
            expires_at=link.expires_at.isoformat(),
            message="This invitation token has expired.",
        )

    if link.invite_status == "accepted":
        return InviteInfoResponse(
            valid=False,
            invite_token=token,
            seller_name=seller_name,
            seller_id=link.seller_id,
            customer_email=customer_email,
            expires_at=link.expires_at.isoformat() if link.expires_at else None,
            message="This invitation token has already been accepted.",
        )

    if link.invite_status == "revoked":
        return InviteInfoResponse(
            valid=False,
            invite_token=token,
            seller_name=seller_name,
            seller_id=link.seller_id,
            customer_email=customer_email,
            expires_at=link.expires_at.isoformat() if link.expires_at else None,
            message="This invitation token has been revoked.",
        )

    return InviteInfoResponse(
        valid=True,
        invite_token=token,
        seller_name=seller_name,
        seller_id=link.seller_id,
        customer_email=customer_email,
        expires_at=link.expires_at.isoformat() if link.expires_at else None,
        message=None,
    )


@router.post("/{token}/accept", response_model=InviteAcceptResponse)
@limiter.limit(settings.RATE_LIMIT_INVITE)
def accept_invite(
    request: Request,
    token: str,
    buyer: CurrentBuyer,
    db: DbSession,
) -> InviteAcceptResponse:
    token_hash = hashlib.sha256(token.strip().encode("utf-8")).hexdigest()
    link = (
        db.query(SellerCustomerLink)
        .filter(SellerCustomerLink.invite_token_hash == token_hash)
        .first()
    )

    if not link:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation link is invalid or does not exist.",
        )

    # Idempotent for the same buyer (accepting again returns success)
    if link.invite_status == "accepted" and link.buyer_id == buyer.id:
        seller = db.query(Seller).filter(Seller.id == link.seller_id).first()
        seller_name = seller.store_name if seller else "Merchant"
        return InviteAcceptResponse(
            success=True,
            message=f"Successfully connected to {seller_name}.",
            seller_name=seller_name,
            seller_id=link.seller_id,
        )

    now = datetime.now(UTC)
    if link.expires_at and ensure_utc(link.expires_at) < now:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation link is invalid or does not exist.",
        )

    if link.invite_status != "pending":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation link is invalid or does not exist.",
        )

    if hasattr(link, "revoked_at") and getattr(link, "revoked_at") is not None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation link is invalid or does not exist.",
        )

    seller = db.query(Seller).filter(Seller.id == link.seller_id).first()
    seller_name = seller.store_name if seller else "Merchant"

    # Check if buyer is already linked to this seller via another link
    existing_link = (
        db.query(SellerCustomerLink)
        .filter(
            SellerCustomerLink.seller_id == link.seller_id,
            SellerCustomerLink.buyer_id == buyer.id,
            SellerCustomerLink.id != link.id,
        )
        .first()
    )

    # Atomic single-use update: verify invite is still pending and not expired/revoked
    update_stmt = (
        update(SellerCustomerLink)
        .where(
            SellerCustomerLink.id == link.id,
            SellerCustomerLink.invite_status == "pending",
            or_(
                SellerCustomerLink.expires_at.is_(None),
                SellerCustomerLink.expires_at > now,
            ),
        )
        .execution_options(synchronize_session=False)
    )
    if hasattr(SellerCustomerLink, "revoked_at"):
        update_stmt = update_stmt.where(SellerCustomerLink.revoked_at.is_(None))

    if existing_link:
        # Do not create duplicate link; consume this invite without creating a duplicate buyer connection
        update_values = {
            "invite_status": "accepted",
            "accepted_at": now,
        }
    else:
        update_values = {
            "buyer_id": buyer.id,
            "invite_status": "accepted",
            "accepted_at": now,
        }

    res = db.execute(update_stmt.values(**update_values))
    if res.rowcount == 0:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Invitation link is invalid or does not exist.",
        )

    db.commit()

    AuditLogService.log_action(
        db=db,
        action="invite.accepted",
        actor_role="buyer",
        actor_id=buyer.user_id,
        seller_id=link.seller_id,
        payload={
            "buyer_id": buyer.id,
        },
    )

    return InviteAcceptResponse(
        success=True,
        message=f"Successfully connected to {seller_name}.",
        seller_name=seller_name,
        seller_id=link.seller_id,
    )
