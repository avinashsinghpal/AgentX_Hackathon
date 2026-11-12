"""Deterministic, idempotent demo database seeder and verifier.

Enforces DEMO_MODE=true and non-production environments at entry. Never alters
PolicyEngine or orchestrator behavior: historical PolicyEvaluation records are
evaluated directly through the real PolicyEvaluationService.
"""

from __future__ import annotations

import hashlib
import os
import random
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.demo.dataset.personas import (
    DEMO_BUYERS,
    DEMO_SELLERS,
    BuyerPersonaSpec,
    SellerPersonaSpec,
)
from app.demo.dataset.scenarios import (
    DEMO_CASES,
    DEMO_NOTIFICATIONS,
    DEMO_ORDERS,
    DEMO_PENDING_INVITE_TOKEN,
    HistoricalCaseSpec,
)
from app.models.action import Action, ActionVerification
from app.models.audit import AuditChainState, AuditLog
from app.models.buyer import Buyer
from app.models.case import ApprovalRequest, Case, CaseMessage
from app.models.file_upload import FileUpload
from app.models.notification import Notification
from app.models.order import Order
from app.models.policy_evaluation import PolicyEvaluation
from app.models.seller import (
    Seller,
    SellerCustomerLink,
    SellerOperations,
    SellerPolicy,
)
from app.models.shipment import Shipment
from app.models.user import User
from app.schemas.policy import (
    DamageClaimsPolicy,
    DelaysPolicy,
    FraudChecksPolicy,
    PolicySchema,
    RefundsPolicy,
    ReturnsPolicy,
    policy_rules_dict,
    policy_to_yaml,
)
from app.services.audit import AuditLogService
from app.services.orders import sync_order_items, sync_tracking_events
from app.services.policy.evaluator import PolicyEvaluationService

# Minimal 1x1 transparent PNG bytes (valid image header, zero external URLs)
_MINIMAL_PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01"
    b"\x08\x06\x00\x00\x00\x1f\x15c4\x00\x00\x00\rIDATx\x9cc`\x00\x02\x00"
    b"\x00\x05\x00\x01\r\n-\xb4\x00\x00\x00\x00IEND\xaeB`\x82"
)

_SEED_RNG_SEED = 20261112


@dataclass
class DemoSeedSummary:
    reset_performed: bool
    sellers_created: int
    buyers_created: int
    orders_created: int
    cases_created: int
    approvals_created: int
    actions_created: int
    notifications_created: int
    skipped_existing: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _assert_demo_seed_allowed() -> None:
    env = (getattr(settings, "ENV", "development") or "development").strip().lower()
    if env in {"production", "prod", "staging"}:
        raise RuntimeError(
            "Demo dataset seeding is strictly forbidden in production or staging."
        )
    if not bool(getattr(settings, "DEMO_MODE", False)):
        raise RuntimeError("Demo dataset seeding requires DEMO_MODE=true.")


def _resolve_demo_password(explicit_password: str | None) -> str:
    candidate = (
        explicit_password
        or getattr(settings, "DEMO_PASSWORD", None)
        or os.environ.get("DEMO_PASSWORD")
    )
    if candidate and candidate.strip():
        return candidate.strip()
    return "SellerResolveDemo#2026"


def _write_demo_evidence_file(
    db: Session,
    *,
    uploader_id: str,
    case_id: str | None,
    filename: str,
) -> FileUpload:
    existing = db.query(FileUpload).filter(FileUpload.stored_filename == filename).first()
    if existing is not None:
        return existing

    upload_dir = Path(getattr(settings, "UPLOAD_DIR", "./uploads") or "./uploads")
    upload_dir.mkdir(parents=True, exist_ok=True)
    file_path = upload_dir / filename
    if not file_path.exists():
        file_path.write_bytes(_MINIMAL_PNG_BYTES)

    row = FileUpload(
        uploader_id=uploader_id,
        case_id=case_id,
        original_filename=filename,
        stored_filename=filename,
        mime_type="image/png",
        file_size_bytes=len(_MINIMAL_PNG_BYTES),
        storage_path=str(file_path),
    )
    db.add(row)
    db.flush()
    return row


def reset_demo_dataset(db: Session) -> int:
    """Remove all seeded demo entities and reset demo seller HMAC audit chains."""
    _assert_demo_seed_allowed()

    demo_emails = {s.email for s in DEMO_SELLERS} | {b.email for b in DEMO_BUYERS}
    demo_users = db.query(User).filter(User.email.in_(demo_emails)).all()
    demo_user_ids = [u.id for u in demo_users]

    demo_sellers = (
        db.query(Seller).filter(Seller.user_id.in_(demo_user_ids)).all()
        if demo_user_ids
        else []
    )
    demo_seller_ids = [s.id for s in demo_sellers]

    demo_buyers = (
        db.query(Buyer).filter(Buyer.user_id.in_(demo_user_ids)).all()
        if demo_user_ids
        else []
    )
    demo_buyer_ids = [b.id for b in demo_buyers]

    if demo_seller_ids:
        demo_case_ids = [
            row[0]
            for row in db.query(Case.id)
            .filter(Case.seller_id.in_(demo_seller_ids))
            .all()
        ]
        if demo_case_ids:
            db.query(ApprovalRequest).filter(
                ApprovalRequest.case_id.in_(demo_case_ids)
            ).delete(synchronize_session=False)
            db.query(CaseMessage).filter(CaseMessage.case_id.in_(demo_case_ids)).delete(
                synchronize_session=False
            )
            db.query(PolicyEvaluation).filter(
                PolicyEvaluation.case_id.in_(demo_case_ids)
            ).delete(synchronize_session=False)

        db.query(ActionVerification).filter(
            ActionVerification.action_id.in_(
                db.query(Action.id).filter(Action.seller_id.in_(demo_seller_ids))
            )
        ).delete(synchronize_session=False)
        db.query(Action).filter(Action.seller_id.in_(demo_seller_ids)).delete(
            synchronize_session=False
        )
        db.query(AuditLog).filter(AuditLog.chain_key.in_(demo_seller_ids)).delete(
            synchronize_session=False
        )
        db.query(AuditChainState).filter(
            AuditChainState.chain_key.in_(demo_seller_ids)
        ).delete(synchronize_session=False)
        db.query(Notification).filter(Notification.seller_id.in_(demo_seller_ids)).delete(
            synchronize_session=False
        )
        db.query(SellerCustomerLink).filter(
            SellerCustomerLink.seller_id.in_(demo_seller_ids)
        ).delete(synchronize_session=False)

    if demo_user_ids:
        db.query(Notification).filter(Notification.user_id.in_(demo_user_ids)).delete(
            synchronize_session=False
        )
        db.query(FileUpload).filter(FileUpload.uploader_id.in_(demo_user_ids)).delete(
            synchronize_session=False
        )
    if demo_buyer_ids:
        db.query(Case).filter(Case.buyer_id.in_(demo_buyer_ids)).delete(
            synchronize_session=False
        )

    removed = len(demo_users)
    for user in demo_users:
        db.delete(user)

    # Also clean pending demo invite row if it survived
    invite_hash = hashlib.sha256(DEMO_PENDING_INVITE_TOKEN.encode("utf-8")).hexdigest()
    db.query(SellerCustomerLink).filter(
        SellerCustomerLink.invite_token_hash == invite_hash
    ).delete(synchronize_session=False)

    db.commit()
    return removed


def _build_prior_v1_policy(policy_v2: PolicySchema) -> PolicySchema:
    return PolicySchema(
        version=1,
        currency=policy_v2.currency,
        returns=ReturnsPolicy(window_days=7),
        refunds=RefundsPolicy(auto_approve_up_to=2000, require_seller_approval_above=2000),
        delays=DelaysPolicy(
            notify_after_days_late=3,
            compensation_per_day_late=150,
            max_delay_compensation=450,
        ),
        damage_claims=DamageClaimsPolicy(require_photo=True, report_within_days=2),
        fraud_checks=FraudChecksPolicy(max_refunds_per_buyer_per_30_days=3),
    )


def _seed_seller(
    db: Session,
    spec: SellerPersonaSpec,
    *,
    password_hash: str,
    now: datetime,
) -> tuple[User, Seller, bool]:
    existing_user = db.query(User).filter(User.email == spec.email).first()
    if existing_user and existing_user.seller is not None:
        return existing_user, existing_user.seller, False

    user = existing_user or User(
        email=spec.email,
        password_hash=password_hash,
        role="seller",
        full_name=spec.full_name,
        phone=None,
        is_active=True,
    )
    if existing_user is None:
        db.add(user)
        db.flush()

    seller = Seller(
        user_id=user.id,
        store_name=spec.store_name,
        store_url=spec.store_url,
        currency="INR",
        status=spec.status,
        onboarding_step=spec.onboarding_step,
    )
    db.add(seller)
    db.flush()

    db.add(
        SellerOperations(
            seller_id=seller.id,
            warehouse_pincodes=list(spec.warehouse_pincodes),
            serviceable_pincodes=list(spec.serviceable_pincodes),
            courier_partners=list(spec.courier_partners),
            cod_enabled=spec.cod_enabled,
            support_email=spec.email,
            support_phone=None,
            business_hours={"mon_sat": "10:00-19:00 IST"},
        )
    )

    if spec.policy is not None:
        if spec.historical_policy_count > 1:
            v1 = _build_prior_v1_policy(spec.policy)
            v1_yaml = policy_to_yaml(v1)
            db.add(
                SellerPolicy(
                    seller_id=seller.id,
                    version=1,
                    is_active=False,
                    policy_yaml=v1_yaml,
                    parsed_rules=policy_rules_dict(v1),
                    currency="INR",
                    content_sha256=hashlib.sha256(v1_yaml.encode("utf-8")).hexdigest(),
                    source="structured",
                    published_by_user_id=user.id,
                    activated_at=now - timedelta(days=45),
                )
            )
            db.flush()

        yaml_str = policy_to_yaml(spec.policy)
        db.add(
            SellerPolicy(
                seller_id=seller.id,
                version=spec.policy.version,
                is_active=True,
                policy_yaml=yaml_str,
                parsed_rules=policy_rules_dict(spec.policy),
                currency="INR",
                content_sha256=hashlib.sha256(yaml_str.encode("utf-8")).hexdigest(),
                source="structured",
                published_by_user_id=user.id,
                activated_at=now - timedelta(days=15),
            )
        )
        AuditLogService.log_action(
            db=db,
            action="policy.published",
            actor_role="seller",
            actor_id=user.id,
            seller_id=seller.id,
            payload={
                "version": spec.policy.version,
                "currency": "INR",
                "store_name": spec.store_name,
            },
            timestamp=now - timedelta(days=15),
            commit=False,
        )
    return user, seller, True


def _seed_buyer(
    db: Session,
    spec: BuyerPersonaSpec,
    *,
    password_hash: str,
) -> tuple[User, Buyer, bool]:
    existing_user = db.query(User).filter(User.email == spec.email).first()
    if existing_user and existing_user.buyer is not None:
        return existing_user, existing_user.buyer, False

    user = existing_user or User(
        email=spec.email,
        password_hash=password_hash,
        role="buyer",
        full_name=spec.full_name,
        phone=None,
        is_active=True,
    )
    if existing_user is None:
        db.add(user)
        db.flush()

    buyer = Buyer(
        user_id=user.id,
        phone=None,
        preferred_language=spec.preferred_language,
        default_shipping_address={
            "name": spec.full_name,
            "line1": f"14 Residency Layout, {spec.city}",
            "city": spec.city,
            "state": spec.state,
            "pincode": spec.pincode,
        },
    )
    db.add(buyer)
    db.flush()
    return user, buyer, True


def _default_tracking_events(
    order_ts: datetime,
    dispatch_city: str,
    dest_city: str,
    shipment_status: str,
    delivered_ts: datetime | None,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = [
        {
            "timestamp": (order_ts + timedelta(hours=5)).isoformat(),
            "location": f"{dispatch_city} Fulfillment Hub",
            "status": "manifested",
            "description": "Order packed and dispatch label generated.",
        },
        {
            "timestamp": (order_ts + timedelta(hours=18)).isoformat(),
            "location": f"{dispatch_city} Regional Hub",
            "status": "in_transit",
            "description": "Parcel scanned at regional linehaul hub.",
        },
    ]
    if shipment_status == "delivered" and delivered_ts is not None:
        events.append(
            {
                "timestamp": delivered_ts.isoformat(),
                "location": dest_city,
                "status": "delivered",
                "description": f"Delivered at {dest_city} destination address.",
            }
        )
    elif shipment_status == "delayed":
        events.append(
            {
                "timestamp": (order_ts + timedelta(days=3)).isoformat(),
                "location": f"{dest_city} Gateway",
                "status": "delayed",
                "description": "Linehaul weather hold; revised transit slot awaited.",
            }
        )
    return events


def _seed_historical_case(
    db: Session,
    spec: HistoricalCaseSpec,
    *,
    order: Order,
    seller: Seller,
    buyer: Buyer,
    evaluator: PolicyEvaluationService,
    now: datetime,
    rng: random.Random,
) -> tuple[Case, int, int]:
    case_ts = now - timedelta(days=spec.days_ago, minutes=rng.randint(5, 180))
    case = Case(
        case_number=spec.case_number,
        order_id=order.id,
        buyer_id=buyer.id,
        seller_id=seller.id,
        issue_category=spec.issue_category,
        customer_narrative=spec.customer_narrative,
        evidence_urls=[],
        status=spec.status,
        decision=spec.decision,
        resolution_type=spec.resolution_type,
        resolved_at=case_ts + timedelta(hours=2) if spec.status in {"resolved", "rejected"} else None,
        created_at=case_ts,
        updated_at=case_ts,
    )
    db.add(case)
    db.flush()

    if spec.seed_evidence_filename:
        upload = _write_demo_evidence_file(
            db,
            uploader_id=buyer.user_id,
            case_id=case.id,
            filename=spec.seed_evidence_filename,
        )
        case.evidence_urls = [upload.id]
        db.flush()

    db.add(
        CaseMessage(
            case_id=case.id,
            sender_role="buyer",
            message=spec.customer_narrative,
            source="live",
            created_at=case_ts,
            updated_at=case_ts,
        )
    )

    AuditLogService.log_action(
        db=db,
        action="case.created",
        actor_role="buyer",
        actor_id=buyer.user_id,
        seller_id=seller.id,
        case_id=case.id,
        payload={"case_number": case.case_number, "order_number": order.order_number},
        timestamp=case_ts,
        commit=False,
    )

    eval_record_id: str | None = None
    eval_summary: dict[str, Any] = {
        "decision": spec.decision or "manual_review",
        "reason_code": "DEMO_HISTORICAL",
        "reason": spec.approval_reason or spec.agent_reply,
        "eligible_amount_minor": order.total_amount,
        "proposed_action": spec.resolution_type or "refund",
    }
    if spec.evaluate_real_policy:
        case_eval = evaluator.evaluate_case(db, case, now=case_ts + timedelta(seconds=5), persist=True)
        eval_record_id = case_eval.record.id
        eval_summary = {
            "decision": case_eval.result.decision.value,
            "reason_code": case_eval.result.reason_code,
            "reason": case_eval.result.reason,
            "eligible_amount_minor": case_eval.result.eligible_amount_minor,
            "proposed_action": case_eval.result.proposed_action,
        }

    actions_added = 0
    action_id: str | None = None
    if spec.action_type and spec.action_status:
        action = Action(
            case_id=case.id,
            order_id=order.id,
            seller_id=seller.id,
            action_type=spec.action_type,
            amount_minor=order.total_amount if spec.action_type != "return_label" else 0,
            currency="INR",
            status=spec.action_status,
            idempotency_key=f"demo-act-{case.case_number.lower()}",
            external_reference=spec.action_ref,
            request_payload={"order_number": order.order_number, "case_number": case.case_number},
            response_payload={
                "status": spec.action_status,
                "reference": spec.action_ref,
            },
            initiated_by="seller" if spec.approval_status == "approved" else "agent",
            failure_reason=(
                "Connector verification timed out" if spec.action_status == "failed" else None
            ),
            completed_at=case_ts + timedelta(minutes=10) if spec.action_status == "succeeded" else None,
            created_at=case_ts + timedelta(minutes=5),
            updated_at=case_ts + timedelta(minutes=10),
        )
        db.add(action)
        db.flush()
        action_id = action.id
        actions_added = 1

        db.add(
            ActionVerification(
                action_id=action.id,
                verification_status="verified" if spec.action_status == "succeeded" else "failed",
                verification_method="mock_payment_connector",
                provider_reference=spec.action_ref,
                provider_response={"verified": spec.action_status == "succeeded"},
                verification_attempt=1,
                verified_at=case_ts + timedelta(minutes=10),
            )
        )
        AuditLogService.log_action(
            db=db,
            action=f"action.{spec.action_status}",
            actor_role="agent",
            seller_id=seller.id,
            case_id=case.id,
            payload={
                "action_id": action.id,
                "action_type": spec.action_type,
                "amount_minor": action.amount_minor,
                "currency": "INR",
                "reference": spec.action_ref,
            },
            timestamp=case_ts + timedelta(minutes=10),
            commit=False,
        )

    approvals_added = 0
    if spec.approval_status:
        proposed_action = str(eval_summary.get("proposed_action") or spec.resolution_type or "refund")
        eligible_minor = int(eval_summary.get("eligible_amount_minor") or order.total_amount)
        approval = ApprovalRequest(
            case_id=case.id,
            seller_id=seller.id,
            policy_evaluation_id=eval_record_id,
            action_id=action_id,
            reason=spec.approval_reason or "Seller exception review requested.",
            auto_evaluation_summary=eval_summary,
            requested_action={
                "type": proposed_action,
                "action": proposed_action,
                "amount_minor": eligible_minor,
                "currency": "INR",
                "order_number": order.order_number,
            },
            requested_amount_minor=eligible_minor,
            currency="INR",
            status=spec.approval_status,
            seller_notes=spec.seller_notes,
            decision_reason=spec.seller_notes if spec.approval_status != "pending" else None,
            approved_by=seller.user_id if spec.approval_status != "pending" else None,
            decided_at=case_ts + timedelta(hours=1) if spec.approval_status != "pending" else None,
            created_at=case_ts + timedelta(minutes=1),
            updated_at=case_ts + timedelta(minutes=1),
        )
        db.add(approval)
        db.flush()
        approvals_added = 1

    if spec.agent_reply:
        db.add(
            CaseMessage(
                case_id=case.id,
                sender_role="agent",
                message=spec.agent_reply,
                decision_badge=spec.decision,
                source="scripted",
                tool_calls=[
                    {
                        "tool_name": "lookup_order",
                        "tool_args": {"order_number": order.order_number},
                        "outcome": f"Retrieved order {order.order_number} (INR {order.total_amount / 100:,.2f}).",
                        "timestamp": case_ts.isoformat(),
                    }
                ],
                created_at=case_ts + timedelta(minutes=1),
                updated_at=case_ts + timedelta(minutes=1),
            )
        )
    if spec.seller_reply:
        db.add(
            CaseMessage(
                case_id=case.id,
                sender_role="seller",
                message=spec.seller_reply,
                decision_badge=spec.decision,
                source="scripted",
                created_at=case_ts + timedelta(hours=1),
                updated_at=case_ts + timedelta(hours=1),
            )
        )

    if spec.status == "resolved":
        case.outcome_details = {
            "action_type": spec.action_type or "refund",
            "amount_minor": order.total_amount,
            "currency": "INR",
            "external_reference": spec.action_ref,
        }

    return case, approvals_added, actions_added


def seed_demo_dataset(
    db: Session,
    *,
    reset: bool = False,
    password: str | None = None,
    now: datetime | None = None,
) -> DemoSeedSummary:
    """Seed the complete INR demo dataset deterministically and idempotently."""
    _assert_demo_seed_allowed()

    reset_performed = False
    if reset:
        reset_demo_dataset(db)
        reset_performed = True

    rng = random.Random(_SEED_RNG_SEED)
    anchor_now = now or datetime.now(UTC)
    resolved_pwd = _resolve_demo_password(password)
    pwd_hash = hash_password(resolved_pwd)

    sellers_created = 0
    buyers_created = 0
    orders_created = 0
    cases_created = 0
    approvals_created = 0
    actions_created = 0
    notifications_created = 0
    skipped_existing = 0

    seller_map: dict[str, Seller] = {}
    seller_city_map: dict[str, str] = {}
    user_by_email: dict[str, User] = {}

    for s_spec in DEMO_SELLERS:
        user, seller, created = _seed_seller(db, s_spec, password_hash=pwd_hash, now=anchor_now)
        seller_map[s_spec.persona_id] = seller
        seller_city_map[s_spec.persona_id] = s_spec.city
        user_by_email[s_spec.email] = user
        if created:
            sellers_created += 1
        else:
            skipped_existing += 1

    buyer_map: dict[str, Buyer] = {}
    buyer_spec_map: dict[str, BuyerPersonaSpec] = {}
    for b_spec in DEMO_BUYERS:
        user, buyer, created = _seed_buyer(db, b_spec, password_hash=pwd_hash)
        buyer_map[b_spec.persona_id] = buyer
        buyer_spec_map[b_spec.persona_id] = b_spec
        user_by_email[b_spec.email] = user
        if created:
            buyers_created += 1
        else:
            skipped_existing += 1

    db.flush()

    order_map: dict[str, Order] = {}
    linked_pairs: set[tuple[str, str]] = set()

    for o_spec in DEMO_ORDERS:
        seller = seller_map[o_spec.seller_id_key]
        existing_order = (
            db.query(Order)
            .filter(Order.seller_id == seller.id, Order.order_number == o_spec.order_number)
            .first()
        )
        if existing_order is not None:
            order_map[o_spec.order_number] = existing_order
            skipped_existing += 1
            continue

        buyer = buyer_map[o_spec.buyer_id_key] if o_spec.buyer_id_key else None
        buyer_spec = buyer_spec_map.get(o_spec.buyer_id_key or "")

        # Keep S3 pending invite order (ORD-S3-3009) unlinked at link-table level,
        # and ORD-S8-8099 unlinked on both Order and link table.
        if buyer is not None and o_spec.scenario_tag != "invite_pending":
            pair = (seller.id, buyer.id)
            if pair not in linked_pairs:
                linked_pairs.add(pair)
                link_exists = (
                    db.query(SellerCustomerLink)
                    .filter(
                        SellerCustomerLink.seller_id == seller.id,
                        SellerCustomerLink.buyer_id == buyer.id,
                    )
                    .first()
                )
                if link_exists is None:
                    db.add(
                        SellerCustomerLink(
                            seller_id=seller.id,
                            buyer_id=buyer.id,
                            invite_status="accepted",
                            accepted_at=anchor_now - timedelta(days=20),
                        )
                    )

        order_ts = anchor_now - timedelta(days=o_spec.order_days_ago, minutes=rng.randint(10, 240))
        total_minor = sum(item.unit_price_minor * item.quantity for item in o_spec.items)
        addr_name = buyer_spec.full_name if buyer_spec else o_spec.customer_email.split("@")[0].replace(".", " ").title()

        order = Order(
            seller_id=seller.id,
            buyer_id=buyer.id if (buyer is not None and o_spec.scenario_tag != "invite_pending") else None,
            order_number=o_spec.order_number,
            customer_email=o_spec.customer_email,
            order_date=order_ts,
            currency="INR",
            total_amount=total_minor,
            payment_method=o_spec.payment_method,
            payment_status=o_spec.payment_status,
            order_status=o_spec.order_status,
            shipping_address={
                "name": addr_name,
                "line1": f"42 Residency Circle, {o_spec.destination_city}",
                "city": o_spec.destination_city,
                "state": o_spec.destination_state,
                "pincode": o_spec.destination_pincode,
            },
            items=[],
        )
        db.add(order)
        db.flush()

        sync_order_items(
            db,
            order,
            [
                {
                    "sku": item.sku,
                    "title": item.title,
                    "quantity": item.quantity,
                    "unit_price_minor": item.unit_price_minor,
                    "returnable": item.returnable,
                    "category": item.category,
                }
                for item in o_spec.items
            ],
        )

        if o_spec.shipment_status and o_spec.tracking_number and o_spec.courier_partner:
            promised_ts = (
                anchor_now - timedelta(days=o_spec.promised_days_ago)
                if o_spec.promised_days_ago is not None
                else order_ts + timedelta(days=4)
            )
            delivered_ts = (
                anchor_now - timedelta(days=o_spec.delivered_days_ago)
                if o_spec.delivered_days_ago is not None
                else None
            )
            shipment = Shipment(
                order_id=order.id,
                courier_partner=o_spec.courier_partner,
                tracking_number=o_spec.tracking_number,
                awb=o_spec.tracking_number,
                dispatch_pincode=o_spec.dispatch_pincode,
                destination_pincode=o_spec.destination_pincode,
                promised_delivery_date=promised_ts,
                actual_delivery_date=delivered_ts,
                status=o_spec.shipment_status,
                tracking_events=[],
            )
            db.add(shipment)
            db.flush()

            raw_events = (
                [
                    {
                        "timestamp": (order_ts + timedelta(hours=ev.hours_after_order)).isoformat(),
                        "status": ev.status,
                        "location": ev.location,
                        "description": ev.description,
                    }
                    for ev in o_spec.tracking_events
                ]
                if o_spec.tracking_events
                else _default_tracking_events(
                    order_ts,
                    seller_city_map[o_spec.seller_id_key],
                    o_spec.destination_city,
                    o_spec.shipment_status,
                    delivered_ts,
                )
            )
            sync_tracking_events(db, shipment, raw_events)

        order_map[o_spec.order_number] = order
        orders_created += 1

    # Seed pending invite for B9 at S3 (Nilgiri Pantry Co.)
    invite_hash = hashlib.sha256(DEMO_PENDING_INVITE_TOKEN.encode("utf-8")).hexdigest()
    existing_invite = (
        db.query(SellerCustomerLink)
        .filter(SellerCustomerLink.invite_token_hash == invite_hash)
        .first()
    )
    if existing_invite is None:
        db.add(
            SellerCustomerLink(
                seller_id=seller_map["S3"].id,
                buyer_id=None,
                invite_token_hash=invite_hash,
                invite_status="pending",
                expires_at=anchor_now + timedelta(days=14),
            )
        )

    # Seed an example uploaded damage photo for B7 (ready to attach or already on upload dir)
    b7_user = user_by_email["sneha.patel@example.org"]
    _write_demo_evidence_file(
        db,
        uploader_id=b7_user.id,
        case_id=None,
        filename="demo-evidence-crock-3003.png",
    )

    evaluator = PolicyEvaluationService()
    case_map: dict[str, Case] = {}
    for c_spec in DEMO_CASES:
        existing_case = db.query(Case).filter(Case.case_number == c_spec.case_number).first()
        if existing_case is not None:
            case_map[c_spec.case_number] = existing_case
            skipped_existing += 1
            continue

        order = order_map[c_spec.order_number]
        seller = db.query(Seller).filter(Seller.id == order.seller_id).one()
        buyer = db.query(Buyer).filter(Buyer.id == order.buyer_id).one()
        case_obj, ap_count, act_count = _seed_historical_case(
            db,
            c_spec,
            order=order,
            seller=seller,
            buyer=buyer,
            evaluator=evaluator,
            now=anchor_now,
            rng=rng,
        )
        case_map[c_spec.case_number] = case_obj
        cases_created += 1
        approvals_created += ap_count
        actions_created += act_count

    for n_spec in DEMO_NOTIFICATIONS:
        target_user = user_by_email.get(n_spec.user_email)
        if target_user is None:
            continue
        seller_id = seller_map[n_spec.seller_key].id if n_spec.seller_key else None
        case_id = case_map[n_spec.case_number].id if n_spec.case_number in case_map else None
        exists = (
            db.query(Notification)
            .filter(
                Notification.user_id == target_user.id,
                Notification.title == n_spec.title,
                Notification.is_demo.is_(True),
            )
            .first()
        )
        if exists is not None:
            skipped_existing += 1
            continue
        ts = anchor_now - timedelta(hours=n_spec.hours_ago)
        db.add(
            Notification(
                user_id=target_user.id,
                seller_id=seller_id,
                case_id=case_id,
                event_type=n_spec.event_type,
                title=n_spec.title,
                body=n_spec.body,
                source="scripted",
                is_demo=True,
                read_at=ts + timedelta(minutes=30) if n_spec.read else None,
                created_at=ts,
                updated_at=ts,
            )
        )
        notifications_created += 1

    db.commit()
    return DemoSeedSummary(
        reset_performed=reset_performed,
        sellers_created=sellers_created,
        buyers_created=buyers_created,
        orders_created=orders_created,
        cases_created=cases_created,
        approvals_created=approvals_created,
        actions_created=actions_created,
        notifications_created=notifications_created,
        skipped_existing=skipped_existing,
    )


def verify_demo_dataset(db: Session) -> dict[str, Any]:
    """Verify demo persona counts, INR consistency, and HMAC audit chains."""
    seller_emails = [s.email for s in DEMO_SELLERS]
    buyer_emails = [b.email for b in DEMO_BUYERS]

    sellers = (
        db.query(Seller)
        .join(User, Seller.user_id == User.id)
        .filter(User.email.in_(seller_emails))
        .all()
    )
    buyers = (
        db.query(Buyer)
        .join(User, Buyer.user_id == User.id)
        .filter(User.email.in_(buyer_emails))
        .all()
    )

    seller_ids = [s.id for s in sellers]
    orders = db.query(Order).filter(Order.seller_id.in_(seller_ids)).all() if seller_ids else []
    cases = db.query(Case).filter(Case.seller_id.in_(seller_ids)).all() if seller_ids else []
    notifications = (
        db.query(Notification).filter(Notification.is_demo.is_(True)).all()
    )

    non_inr_orders = [o.order_number for o in orders if (o.currency or "").upper() != "INR"]
    audit_failures: list[dict[str, Any]] = []
    for seller in sellers:
        is_valid, reason = AuditLogService.verify_chain(db, seller_id=seller.id)
        if not is_valid:
            audit_failures.append({"seller_id": seller.id, "reason": reason})

    report = {
        "ok": (
            len(sellers) == len(DEMO_SELLERS)
            and len(buyers) == len(DEMO_BUYERS)
            and len(orders) >= len(DEMO_ORDERS)
            and len(cases) >= len(DEMO_CASES)
            and len(non_inr_orders) == 0
            and len(audit_failures) == 0
        ),
        "counts": {
            "sellers": len(sellers),
            "buyers": len(buyers),
            "orders": len(orders),
            "cases": len(cases),
            "notifications": len(notifications),
        },
        "non_inr_orders": non_inr_orders,
        "audit_failures": audit_failures,
    }
    return report
