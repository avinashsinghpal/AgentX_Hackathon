"""In-app notification endpoints for buyers and sellers."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.api.deps import CurrentBuyer, CurrentSeller, DbSession
from app.models.notification import Notification

buyer_notifications_router = APIRouter(prefix="/notifications", tags=["Buyer Notifications"])
seller_notifications_router = APIRouter(prefix="/notifications", tags=["Seller Notifications"])


def _serialize_notification(n: Notification) -> dict[str, Any]:
    return {
        "id": n.id,
        "event_type": n.event_type,
        "title": n.title,
        "body": n.body,
        "case_id": n.case_id,
        "seller_id": n.seller_id,
        "source": n.source,
        "is_demo": n.is_demo,
        "read": n.read_at is not None,
        "read_at": n.read_at.isoformat() if n.read_at else None,
        "created_at": n.created_at.isoformat(),
    }


def _list_for_user(db: DbSession, user_id: str, limit: int = 25) -> dict[str, Any]:
    rows = (
        db.query(Notification)
        .filter(Notification.user_id == user_id)
        .order_by(Notification.created_at.desc())
        .limit(max(1, min(limit, 100)))
        .all()
    )
    unread_count = (
        db.query(Notification)
        .filter(Notification.user_id == user_id, Notification.read_at.is_(None))
        .count()
    )
    return {
        "unread_count": unread_count,
        "items": [_serialize_notification(n) for n in rows],
    }


def _mark_read_for_user(db: DbSession, user_id: str, notification_id: str) -> dict[str, Any]:
    row = (
        db.query(Notification)
        .filter(Notification.id == notification_id, Notification.user_id == user_id)
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
        )
    if row.read_at is None:
        row.read_at = datetime.now(UTC)
        db.commit()
        db.refresh(row)
    return _serialize_notification(row)


def _mark_all_read_for_user(db: DbSession, user_id: str) -> dict[str, Any]:
    now = datetime.now(UTC)
    unread = (
        db.query(Notification)
        .filter(Notification.user_id == user_id, Notification.read_at.is_(None))
        .all()
    )
    for row in unread:
        row.read_at = now
    db.commit()
    return {"marked_read": len(unread)}


@buyer_notifications_router.get("")
def list_buyer_notifications(buyer: CurrentBuyer, db: DbSession, limit: int = 25) -> dict[str, Any]:
    return _list_for_user(db, buyer.user_id, limit=limit)


@buyer_notifications_router.post("/{notification_id}/read")
def mark_buyer_notification_read(
    notification_id: str,
    buyer: CurrentBuyer,
    db: DbSession,
) -> dict[str, Any]:
    return _mark_read_for_user(db, buyer.user_id, notification_id)


@buyer_notifications_router.post("/read-all")
def mark_all_buyer_notifications_read(buyer: CurrentBuyer, db: DbSession) -> dict[str, Any]:
    return _mark_all_read_for_user(db, buyer.user_id)


@seller_notifications_router.get("")
def list_seller_notifications(seller: CurrentSeller, db: DbSession, limit: int = 25) -> dict[str, Any]:
    return _list_for_user(db, seller.user_id, limit=limit)


@seller_notifications_router.post("/{notification_id}/read")
def mark_seller_notification_read(
    notification_id: str,
    seller: CurrentSeller,
    db: DbSession,
) -> dict[str, Any]:
    return _mark_read_for_user(db, seller.user_id, notification_id)


@seller_notifications_router.post("/read-all")
def mark_all_seller_notifications_read(seller: CurrentSeller, db: DbSession) -> dict[str, Any]:
    return _mark_all_read_for_user(db, seller.user_id)

