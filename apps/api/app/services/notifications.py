"""Notification service for persisted buyer and merchant alerts."""

from __future__ import annotations

from sqlalchemy.orm import Session

from app.demo.language import detect_case_language
from app.demo.library import is_demo_mode_active, is_scripted_mode
from app.demo.responder import build_case_slots, load_active_policy_schema
from app.demo.summarizer import ScriptedSummarizer, format_inr
from app.models.buyer import Buyer
from app.models.case import ApprovalRequest, Case, CaseMessage
from app.models.notification import Notification
from app.models.order import Order
from app.models.seller import Seller
from app.models.shipment import Shipment
from app.services.policy.evaluator import EvaluationResult


def create_notification(
    db: Session,
    *,
    user_id: str,
    event_type: str,
    title: str,
    body: str,
    seller_id: str | None = None,
    case_id: str | None = None,
    source: str | None = None,
    commit: bool = True,
) -> Notification:
    """Persist a Notification row for a buyer or seller user."""
    effective_source = source or ("scripted" if is_scripted_mode() else "live")
    notif = Notification(
        user_id=user_id,
        seller_id=seller_id,
        case_id=case_id,
        event_type=event_type,
        title=title[:255],
        body=body,
        source=effective_source,
        is_demo=is_demo_mode_active(),
    )
    db.add(notif)
    if commit:
        db.commit()
        db.refresh(notif)
    else:
        db.flush()
    return notif


def _buyer_language_for_case(db: Session, case: Case, buyer: Buyer | None) -> str:
    prior_buyer_messages = [
        m.message
        for m in db.query(CaseMessage)
        .filter(CaseMessage.case_id == case.id, CaseMessage.sender_role == "buyer")
        .order_by(CaseMessage.created_at.asc())
        .all()
    ]
    return detect_case_language(
        case.customer_narrative,
        preferred_language=getattr(buyer, "preferred_language", "en"),
        prior_buyer_messages=prior_buyer_messages,
    )


def notify_case_outcome(
    db: Session,
    *,
    case: Case,
    order: Order,
    seller: Seller | None,
    buyer: Buyer | None = None,
    badge: str,
    evaluation: EvaluationResult | None = None,
    approval: ApprovalRequest | None = None,
    shipment: Shipment | None = None,
    commit: bool = True,
) -> list[Notification]:
    """Create role-appropriate notifications for resolution or approval requests."""
    if buyer is None:
        buyer = db.query(Buyer).filter(Buyer.id == case.buyer_id).first()
    if shipment is None:
        shipment = (
            db.query(Shipment)
            .filter(Shipment.order_id == order.id)
            .order_by(Shipment.created_at.desc())
            .first()
        )
    policy = load_active_policy_schema(db, seller)
    scripted = is_scripted_mode()
    source = "scripted" if scripted else "live"
    buyer_lang = _buyer_language_for_case(db, case, buyer)

    refund_minor = (
        (approval.requested_amount_minor if approval else None)
        or (evaluation.eligible_amount_minor if evaluation else None)
        or order.total_amount
    )
    proposed_action = evaluation.proposed_action if evaluation else "refund"

    created: list[Notification] = []

    if badge == "needs_approval" and seller is not None and seller.user_id:
        slots = build_case_slots(
            case=case,
            order=order,
            seller=seller,
            shipment=shipment,
            buyer=buyer,
            policy=policy,
            reason_summary=(approval.reason if approval else (evaluation.reason if evaluation else "")),
            proposed_action=proposed_action,
            refund_minor=refund_minor,
            language="en",
        )
        if scripted:
            title, body = ScriptedSummarizer.compose_notification(
                event_type="approval_requested",
                slots=slots,
                language="en",
            )
        else:
            title = f"Review needed: {case.case_number} ({format_inr(refund_minor, order.currency)})"
            body = f"{slots['first_name']} submitted {case.case_number} on order {order.order_number} requiring review."
        created.append(
            create_notification(
                db,
                user_id=seller.user_id,
                seller_id=seller.id,
                case_id=case.id,
                event_type="approval_requested",
                title=title,
                body=body,
                source=source,
                commit=False,
            )
        )

    elif badge == "executed" and buyer is not None and buyer.user_id:
        slots = build_case_slots(
            case=case,
            order=order,
            seller=seller,
            shipment=shipment,
            buyer=buyer,
            policy=policy,
            reason_summary=(evaluation.reason if evaluation else ""),
            proposed_action=proposed_action,
            refund_minor=refund_minor,
            language=buyer_lang,
        )
        if scripted:
            title, body = ScriptedSummarizer.compose_notification(
                event_type="case_resolved",
                slots=slots,
                language=buyer_lang,
            )
        else:
            title = f"Case {case.case_number} resolved ({order.order_number})"
            body = f"Verified {slots['refund_method']} of {slots['refund_amount']} completed for {slots['item_name']}."
        created.append(
            create_notification(
                db,
                user_id=buyer.user_id,
                seller_id=case.seller_id,
                case_id=case.id,
                event_type="case_resolved",
                title=title,
                body=body,
                source=source,
                commit=False,
            )
        )

    if created and commit:
        db.commit()
        for n in created:
            db.refresh(n)
    return created


def notify_approval_decision(
    db: Session,
    *,
    case: Case,
    order: Order,
    seller: Seller,
    decision: str,
    amount_minor: int | None = None,
    refund_method: str = "refund",
    commit: bool = True,
) -> Notification | None:
    """Notify buyer when a merchant approves or rejects a pending exception."""
    buyer = db.query(Buyer).filter(Buyer.id == case.buyer_id).first()
    if buyer is None or not buyer.user_id:
        return None
    policy = load_active_policy_schema(db, seller)
    buyer_lang = _buyer_language_for_case(db, case, buyer)
    scripted = is_scripted_mode()
    event_type = "approval_approved" if decision == "approved" else "approval_rejected"
    slots = build_case_slots(
        case=case,
        order=order,
        seller=seller,
        shipment=None,
        buyer=buyer,
        policy=policy,
        proposed_action=refund_method,
        refund_minor=amount_minor or order.total_amount,
        language=buyer_lang,
    )
    if scripted:
        title, body = ScriptedSummarizer.compose_notification(
            event_type=event_type,
            slots=slots,
            language=buyer_lang,
        )
    else:
        title = (
            f"Approved by {seller.store_name}: {case.case_number}"
            if decision == "approved"
            else f"Update on {case.case_number} ({order.order_number})"
        )
        body = (
            f"Your exception on {order.order_number} was approved ({slots['refund_amount']})."
            if decision == "approved"
            else f"{seller.store_name} declined the exception request on {order.order_number}."
        )
    return create_notification(
        db,
        user_id=buyer.user_id,
        seller_id=seller.id,
        case_id=case.id,
        event_type=event_type,
        title=title,
        body=body,
        source="scripted" if scripted else "live",
        commit=commit,
    )


def notify_escalation_to_seller(
    db: Session,
    *,
    case: Case,
    order: Order,
    seller: Seller | None,
    buyer: Buyer | None,
    commit: bool = True,
) -> Notification | None:
    """Notify the merchant team when a buyer requests direct seller help or escalates."""
    if seller is None or not seller.user_id:
        return None
    policy = load_active_policy_schema(db, seller)
    scripted = is_scripted_mode()
    slots = build_case_slots(
        case=case,
        order=order,
        seller=seller,
        shipment=None,
        buyer=buyer,
        policy=policy,
        language="en",
    )
    if scripted:
        title, body = ScriptedSummarizer.compose_notification(
            event_type="escalated_to_seller",
            slots=slots,
            language="en",
        )
    else:
        title = f"Buyer escalated {case.case_number} ({order.order_number})"
        body = f"{slots['first_name']} asked for direct merchant follow-up on {case.case_number}."
    return create_notification(
        db,
        user_id=seller.user_id,
        seller_id=seller.id,
        case_id=case.id,
        event_type="escalated_to_seller",
        title=title,
        body=body,
        source="scripted" if scripted else "live",
        commit=commit,
    )
