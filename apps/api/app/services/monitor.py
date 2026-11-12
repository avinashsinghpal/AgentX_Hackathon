"""Proactive shipment monitoring.

The monitor reuses the same policy engine, action service, idempotency keys,
verification and audit trail as interactive resolution.  A delayed shipment
never implies compensation is authorized: the seller policy must configure it
and the action must be verified before it is reported as executed.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from apscheduler.executors.asyncio import AsyncIOExecutor
from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.logging import logger
from app.db.session import SessionLocal
from app.demo import message_source as _demo_message_source
from app.demo.language import normalize_language
from app.demo.library import is_scripted_mode
from app.demo.responder import build_case_slots
from app.demo.summarizer import ScriptedSummarizer
from app.models.action import Action
from app.models.buyer import Buyer
from app.models.case import Case, CaseMessage
from app.models.order import Order
from app.models.seller import Seller
from app.models.session import SessionModel
from app.models.shipment import Shipment
from app.schemas.policy import default_policy
from app.services.actions.service import ActionService
from app.services.approvals import ApprovalService
from app.services.audit import AuditLogService
from app.services.notifications import create_notification
from app.services.policy.evaluator import PolicyEvaluationService
from app.services.policy.result import Decision

ACTIVE_SHIPMENT_STATUSES = ("in_transit", "delayed", "manifested", "failed_attempt")


def ensure_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _days_late(now: datetime, promised: datetime) -> int:
    return max(0, int((ensure_utc(now) - ensure_utc(promised)).total_seconds() // 86400))


def run_delay_monitor_cycle(
    db: Session,
    now: datetime | None = None,
    *,
    evaluations: PolicyEvaluationService | None = None,
    actions: ActionService | None = None,
    approvals: ApprovalService | None = None,
) -> list[dict[str, Any]]:
    """Scan active shipments for overdue delivery promises.

    Returns the compensations that were executed and verified in this cycle.
    Repeated cycles cannot duplicate a credit: a succeeded wallet-credit action
    for the order is skipped, and the deterministic idempotency key prevents a
    second provider operation for the same policy version and amount.
    """
    current = now or datetime.now(UTC)
    evaluations = evaluations or PolicyEvaluationService()
    actions = actions or ActionService()
    approvals = approvals or ApprovalService(actions)

    shipments = (
        db.query(Shipment)
        .filter(
            Shipment.status.in_(ACTIVE_SHIPMENT_STATUSES),
            Shipment.promised_delivery_date.isnot(None),
        )
        .all()
    )

    remedies: list[dict[str, Any]] = []

    for shipment in shipments:
        if not shipment.promised_delivery_date:
            continue
        if current <= ensure_utc(shipment.promised_delivery_date):
            continue

        order = db.query(Order).filter(Order.id == shipment.order_id).first()
        if order is None or order.buyer_id is None:
            # Compensation cannot be attributed without a buyer on the order.
            continue

        already_credited = (
            db.query(Action)
            .filter(
                Action.order_id == order.id,
                Action.action_type == "wallet_credit",
                Action.status == "succeeded",
            )
            .first()
        )
        if already_credited is not None:
            continue

        days_late = _days_late(current, shipment.promised_delivery_date)

        evaluation = evaluations.evaluate_delay(db, order, shipment, now=current, persist=True)
        result = evaluation.result

        if result.decision is Decision.NOT_ELIGIBLE:
            logger.info(
                "Delay monitor skipped order %s: %s", order.order_number, result.reason_code
            )
            continue

        case = (
            db.query(Case)
            .filter(Case.order_id == order.id, Case.issue_category == "delay")
            .order_by(Case.created_at.asc())
            .first()
        )
        if case is None:
            case = Case(
                case_number=f"CAS-DELAY-{uuid.uuid4().hex[:6].upper()}",
                seller_id=order.seller_id,
                buyer_id=order.buyer_id,
                order_id=order.id,
                status="investigating",
                issue_category="delay",
                customer_narrative=(
                    "System detected a carrier shipment delay exceeding the promised delivery date."
                ),
                evidence_urls=[],
            )
            db.add(case)
            db.commit()
            db.refresh(case)

        if result.decision in {Decision.NEEDS_APPROVAL, Decision.MANUAL_REVIEW}:
            approvals.request_for_evaluation(
                db,
                case=case,
                evaluation=result,
                evaluation_id=evaluation.record.id if evaluation.record is not None else None,
                now=current,
            )
            logger.info(
                "Delay compensation for order %s requires seller approval: %s",
                order.order_number,
                result.reason_code,
            )
            continue

        run = actions.execute_delay_compensation(
            db,
            case=case,
            order=order,
            evaluation=result,
            extra_details={
                "days_late": days_late,
                "carrier": shipment.courier_partner,
                "tracking_number": shipment.tracking_number,
                "compensation_amount": result.eligible_amount_minor / 100.0,
            },
        )

        if not run.executed:
            AuditLogService.log_action(
                db=db,
                action="delay.compensation_failed",
                actor_role="system",
                actor_id=None,
                seller_id=order.seller_id,
                case_id=case.id,
                payload={
                    "order_number": order.order_number,
                    "action_id": run.action.id,
                    "status": run.status,
                    "failure_reason": run.reason,
                },
            )
            if not case.messages:
                seller_rec = db.query(Seller).filter(Seller.id == order.seller_id).first()
                buyer_rec = (
                    db.query(Buyer).filter(Buyer.id == case.buyer_id).first()
                    if case.buyer_id
                    else None
                )
                fail_text = (
                    ScriptedSummarizer.compose_proactive_delay_message(
                        order=order,
                        shipment=shipment,
                        seller=seller_rec,
                        days_late=days_late,
                        compensation_minor=run.action.amount_minor,
                        verified=False,
                        language=normalize_language(getattr(buyer_rec, "preferred_language", "en")),
                    )
                    if is_scripted_mode()
                    else (
                        "Proactive Transit Monitor: your shipment is delayed. The delay "
                        "compensation could not be verified, so no credit was applied. "
                        "The compensation will be retried, and it cannot be duplicated."
                    )
                )
                db.add(
                    CaseMessage(
                        case_id=case.id,
                        sender_role="agent",
                        message=fail_text,
                        decision_badge="needs_approval",
                        source=_demo_message_source(),
                    )
                )
                db.commit()
            logger.warning(
                "Delay compensation for order %s was not verified: %s",
                order.order_number,
                run.reason,
            )
            continue

        compensation_major = (run.action.amount_minor or 0) / 100.0
        seller_rec = db.query(Seller).filter(Seller.id == order.seller_id).first()
        buyer_rec = (
            db.query(Buyer).filter(Buyer.id == case.buyer_id).first()
            if case.buyer_id
            else None
        )
        buyer_lang = normalize_language(getattr(buyer_rec, "preferred_language", "en"))
        delay_text = (
            ScriptedSummarizer.compose_proactive_delay_message(
                order=order,
                shipment=shipment,
                seller=seller_rec,
                days_late=days_late,
                compensation_minor=run.action.amount_minor,
                verified=True,
                language=buyer_lang,
            )
            if is_scripted_mode()
            else (
                f"Proactive Transit Monitor: your shipment with {shipment.courier_partner} "
                f"(AWB: {shipment.tracking_number}) is currently {days_late} days overdue "
                "beyond the promised delivery date. In accordance with the merchant policy, "
                f"a wallet credit of {order.currency} {compensation_major:.2f} has been "
                "applied to your account while we expedite courier delivery."
            )
        )
        db.add(
            CaseMessage(
                case_id=case.id,
                sender_role="agent",
                message=delay_text,
                tool_calls=[
                    {
                        "tool_name": "proactive_delay_monitor",
                        "tool_args": {
                            "order_number": order.order_number,
                            "awb": shipment.tracking_number,
                        },
                        "outcome": (
                            f"Shipment is {days_late} days late. Verified wallet credit of "
                            f"{order.currency} {compensation_major:.2f} "
                            f"(reference {run.action.external_reference})."
                        ),
                        "timestamp": current.isoformat(),
                    }
                ],
                decision_badge="executed",
                source=_demo_message_source(),
            )
        )
        if buyer_rec is not None and buyer_rec.user_id:
            slots = build_case_slots(
                case=case,
                order=order,
                seller=seller_rec,
                shipment=shipment,
                buyer=buyer_rec,
                policy=default_policy(order.currency),
                refund_minor=run.action.amount_minor,
                language=buyer_lang,
            )
            if is_scripted_mode():
                n_title, n_body = ScriptedSummarizer.compose_notification(
                    event_type="delay_compensation",
                    slots=slots,
                    language=buyer_lang,
                )
            else:
                n_title = f"Delay credit issued on {order.order_number}"
                n_body = f"Verified store credit of {slots['refund_amount']} applied."
            create_notification(
                db,
                user_id=buyer_rec.user_id,
                seller_id=order.seller_id,
                case_id=case.id,
                event_type="delay_compensation",
                title=n_title,
                body=n_body,
                source=_demo_message_source(),
                commit=False,
            )
        db.commit()

        AuditLogService.log_action(
            db=db,
            action="delay.proactive_compensated",
            actor_role="system",
            actor_id=None,
            seller_id=order.seller_id,
            case_id=case.id,
            payload={
                "order_number": order.order_number,
                "awb": shipment.tracking_number,
                "days_late": days_late,
                "compensation_amount": compensation_major,
                "compensation_minor": run.action.amount_minor,
                "action_id": run.action.id,
                "provider_reference": run.action.external_reference,
                "policy_version": result.policy_version,
            },
        )

        remedies.append(
            {
                "case_number": case.case_number,
                "order_number": order.order_number,
                "days_late": days_late,
                "compensation": compensation_major,
                "action_id": run.action.id,
            }
        )

    return remedies


# Background scheduler instance
scheduler = AsyncIOScheduler(
    executors={
        "default": AsyncIOExecutor(),
        "threadpool": ThreadPoolExecutor(max_workers=2),
    }
)


def scheduled_monitor_tick() -> None:
    """Invoked on periodic scheduler interval."""
    try:
        with SessionLocal() as db:
            remedies = run_delay_monitor_cycle(db)
            if remedies:
                logger.info(
                    "Proactive delay monitor executed %d remedies: %s", len(remedies), remedies
                )
    except Exception as exc:
        logger.error("Error during scheduled monitor tick: %s", exc)


def purge_expired_sessions() -> int:
    """Purge sessions expired or revoked past 30 days to keep the sessions table bounded."""
    cutoff = datetime.now(UTC) - timedelta(days=30)
    try:
        with SessionLocal() as db:
            deleted = (
                db.query(SessionModel)
                .filter((SessionModel.expires_at < cutoff) | (SessionModel.revoked_at < cutoff))
                .delete(synchronize_session=False)
            )
            db.commit()
            if deleted > 0:
                logger.info("Purged %d expired sessions older than 30 days.", deleted)
            return deleted
    except Exception as exc:
        logger.error("Error during expired session purge: %s", exc)
        return 0


def start_proactive_monitor() -> None:
    if not scheduler.running:
        scheduler.add_job(
            scheduled_monitor_tick,
            "interval",
            seconds=60,
            id="proactive_delay_monitor",
            # Run in a thread so the sync DB work never blocks the async event loop.
            executor="threadpool",
            max_instances=1,
            coalesce=True,
        )
        scheduler.add_job(
            purge_expired_sessions,
            "interval",
            hours=1,
            id="purge_expired_sessions",
            executor="threadpool",
            max_instances=1,
            coalesce=True,
        )
        scheduler.start()
        logger.info(
            "APScheduler Proactive Delay Monitor started (interval=60s, configured=%dmin).",
            settings.PROACTIVE_MONITOR_INTERVAL_MINUTES,
        )


def stop_proactive_monitor() -> None:
    if scheduler.running:
        scheduler.shutdown(wait=False)
        logger.info("APScheduler Proactive Delay Monitor stopped.")
