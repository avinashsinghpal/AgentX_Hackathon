from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import or_

from app.api.deps import CurrentBuyer, DbSession
from app.core.config import settings
from app.core.limiter import get_user_or_ip, limiter
from app.models.order import Order
from app.models.seller import Seller, SellerCustomerLink
from app.models.shipment import Shipment
from app.schemas.buyer import BuyerOrderSummary, OrderLinkRequest
from app.services.audit import AuditLogService
from app.services.orders import order_items_payload

router = APIRouter(prefix="/orders", tags=["Buyer Orders"])


@router.get("", response_model=list[BuyerOrderSummary])
def get_buyer_orders(
    buyer: CurrentBuyer,
    db: DbSession,
) -> list[BuyerOrderSummary]:
    query = db.query(Order).filter(Order.buyer_id == buyer.id)

    orders = query.order_by(Order.order_date.desc()).all()
    results: list[BuyerOrderSummary] = []

    for o in orders:
        seller = db.query(Seller).filter(Seller.id == o.seller_id).first()
        seller_name = seller.store_name if seller else "Merchant"

        shipment = (
            db.query(Shipment)
            .filter(Shipment.order_id == o.id)
            .order_by(Shipment.created_at.desc())
            .first()
        )

        normalized_items: list[dict[str, Any]] = order_items_payload(o)

        results.append(
            BuyerOrderSummary(
                id=o.id,
                order_number=o.order_number,
                seller_id=o.seller_id,
                seller_name=seller_name,
                order_date=o.order_date.isoformat(),
                total_amount=o.total_amount / 100.0,
                currency=o.currency,
                payment_method=o.payment_method,
                payment_status=o.payment_status,
                order_status=o.order_status,
                items_count=len(normalized_items),
                items=normalized_items,
                tracking_number=shipment.tracking_number if shipment else None,
                carrier=shipment.courier_partner if shipment else None,
                delivery_date=shipment.actual_delivery_date.isoformat()
                if shipment and shipment.actual_delivery_date
                else None,
                eligible_for_complaint=o.order_status in ["delivered", "shipped", "placed"],
            )
        )

    return results


@router.post("/link", response_model=BuyerOrderSummary)
@limiter.limit(settings.RATE_LIMIT_ORDER_LINK, key_func=get_user_or_ip)
def link_order(
    request: Request,
    data: OrderLinkRequest,
    buyer: CurrentBuyer,
    db: DbSession,
) -> BuyerOrderSummary:
    generic_error = (
        "We could not verify this order. Check the order number and the email address on the order."
    )

    buyer_user = buyer.user
    buyer_email = (buyer_user.email.strip().lower()) if (buyer_user and buyer_user.email) else ""

    seller_id = data.seller_id.strip()
    order_number = data.order_number.strip()

    order = (
        db.query(Order)
        .filter(
            Order.order_number == order_number,
            Order.seller_id == seller_id,
        )
        .first()
    )

    is_valid = True
    if not order:
        is_valid = False
    elif not order.customer_email:
        # Orders with no customer_email cannot be self-linked; seller must assign them
        is_valid = False
    elif order.customer_email.strip().lower() != buyer_email:
        is_valid = False
    elif order.buyer_id is not None and order.buyer_id != buyer.id:
        is_valid = False

    if not is_valid:
        AuditLogService.log_action(
            db=db,
            action="order.link_failed",
            actor_role="buyer",
            actor_id=buyer.user_id,
            seller_id=seller_id,
            payload={
                "buyer_id": buyer.id,
                "seller_id": seller_id,
            },
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=generic_error,
        )

    order.buyer_id = buyer.id
    db.commit()
    db.refresh(order)

    seller = db.query(Seller).filter(Seller.id == order.seller_id).first()
    seller_name = seller.store_name if seller else "Merchant"

    shipment = (
        db.query(Shipment)
        .filter(Shipment.order_id == order.id)
        .order_by(Shipment.created_at.desc())
        .first()
    )

    items_list: list[dict[str, Any]] = order_items_payload(order)

    return BuyerOrderSummary(
        id=order.id,
        order_number=order.order_number,
        seller_id=order.seller_id,
        seller_name=seller_name,
        order_date=order.order_date.isoformat(),
        total_amount=order.total_amount / 100.0,
        currency=order.currency,
        payment_method=order.payment_method,
        payment_status=order.payment_status,
        order_status=order.order_status,
        items_count=len(items_list),
        items=items_list,
        tracking_number=shipment.tracking_number if shipment else None,
        carrier=shipment.courier_partner if shipment else None,
        delivery_date=shipment.actual_delivery_date.isoformat()
        if shipment and shipment.actual_delivery_date
        else None,
        eligible_for_complaint=order.order_status in ["delivered", "shipped", "placed"],
    )
