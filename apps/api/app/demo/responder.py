"""Deterministic scripted LLM responder for SellerResolve Demo Mode.

Replaces only language-model prose composition behind the standard LLMClient
interface while preserving all real pipeline investigation, policy evaluation,
authorization, action execution, and audit logging.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.demo.intent import IntentMatch, classify_intent
from app.demo.language import detect_case_language, normalize_language
from app.demo.library import (
    get_intent_variants,
    get_scenario_variants,
    render_template,
)
from app.demo.summarizer import (
    buyer_display_name,
    format_inr,
    order_primary_item_title,
)
from app.models.action import Action
from app.models.buyer import Buyer
from app.models.case import Case, CaseMessage
from app.models.order import Order
from app.models.policy_evaluation import PolicyEvaluation
from app.models.seller import Seller, SellerPolicy
from app.models.shipment import Shipment
from app.schemas.policy import (
    PolicySchema,
    default_policy,
    normalize_parsed_rules,
    parse_and_validate_yaml,
)
from app.services.llm.client import (
    FakeLLMClient,
    GeminiLLMClient,
    LLMClient,
    LLMMessage,
    LLMResponse,
    sanitize_no_emoji,
)

if TYPE_CHECKING:
    from app.services.resolution import DecisionOutcome, Investigation


def stable_variant_index(case_id: str, turn_index: int, pool_size: int) -> int:
    """Select a deterministic variant index across processes using SHA-256."""
    if pool_size <= 1:
        return 0
    digest = hashlib.sha256(f"{case_id}:{turn_index}".encode("utf-8")).digest()
    value = int.from_bytes(digest[:8], "big")
    return value % pool_size


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def load_active_policy_schema(
    db: Session | None,
    seller: Seller | None,
) -> PolicySchema:
    if db is not None and seller is not None:
        record = (
            db.query(SellerPolicy)
            .filter(SellerPolicy.seller_id == seller.id, SellerPolicy.is_active.is_(True))
            .order_by(SellerPolicy.version.desc())
            .first()
        )
        if record is not None:
            parsed = normalize_parsed_rules(record.parsed_rules)
            if parsed is not None:
                return parsed
            ok, yaml_parsed, _err = parse_and_validate_yaml(record.policy_yaml)
            if ok and yaml_parsed is not None:
                return yaml_parsed
    return default_policy("INR")


def _count_recent_buyer_refunds(db: Session | None, buyer_id: str | None) -> int:
    if db is None or not buyer_id:
        return 0
    cutoff = datetime.now(UTC) - timedelta(days=30)
    return (
        db.query(Action)
        .join(Case, Action.case_id == Case.id)
        .filter(
            Case.buyer_id == buyer_id,
            Action.action_type.in_(["refund", "store_credit"]),
            Action.status == "succeeded",
            Action.created_at >= cutoff,
        )
        .count()
    )


def _refund_method_label(
    *,
    proposed_action: str | None,
    payment_method: str | None,
    cod_method: str = "store_credit",
    language: str = "en",
) -> str:
    action = (proposed_action or "refund").strip().lower()
    if action in {"store_credit", "wallet_credit"} or (
        (payment_method or "").strip().lower() == "cod" and cod_method == "store_credit"
    ):
        if language == "hi":
            return "\u0938\u094d\u091f\u094b\u0930 \u0915\u094d\u0930\u0947\u0921\u093f\u091f"
        return "store credit"
    if action in {"return", "return_label"}:
        if language == "hi":
            return "\u0930\u093f\u091f\u0930\u094d\u0928 \u0930\u093f\u092b\u0902\u0921"
        return "return pickup and refund"
    if action == "replacement":
        if language == "hi":
            return "\u0930\u093f\u092a\u094d\u0932\u0947\u0938\u092e\u0947\u0902\u091f"
        return "replacement"
    if action in {"cancellation", "cancel_order"}:
        if language == "hi":
            return "\u0911\u0930\u094d\u0921\u0930 \u0915\u0948\u0902\u0938\u093f\u0932\u0947\u0936\u0928 \u0930\u093f\u092b\u0902\u0921"
        return "cancellation refund"
    if language == "hi":
        return "\u0930\u093f\u092b\u0902\u0921"
    return "refund"


def _localized_next_step(case: Case, language: str) -> str:
    status = (case.status or "open").strip().lower()
    if language == "hi":
        mapping = {
            "resolved": "\u092f\u0939 \u0915\u0947\u0938 \u0938\u092e\u093e\u0927\u093f\u0924 \u0939\u094b \u091a\u0941\u0915\u093e \u0939\u0948 \u0914\u0930 \u0938\u092d\u0940 \u0935\u093f\u0935\u0930\u0923 \u091f\u093e\u0907\u092e\u0932\u093e\u0907\u0928 \u092e\u0947\u0902 \u0938\u0941\u0930\u0915\u094d\u0937\u093f\u0924 \u0939\u0948\u0902\u0964",
            "pending_approval": "\u0938\u0947\u0932\u0930 \u0915\u0940 \u0938\u092e\u0940\u0915\u094d\u0937\u093e \u092a\u0942\u0930\u0940 \u0939\u094b\u0924\u0947 \u0939\u0940 \u0906\u092a\u0915\u094b \u0938\u0942\u091a\u0928\u093e \u092e\u093f\u0932\u0947\u0917\u0940\u0964",
            "rejected": "\u0905\u0917\u0930 \u0906\u092a\u0915\u0947 \u092a\u093e\u0938 \u0915\u094b\u0908 \u0928\u092f\u093e \u0938\u092c\u0942\u0924 \u0939\u0948, \u0924\u094b \u092f\u0939\u093e\u0902 \u092b\u094b\u091f\u094b \u0905\u092a\u0932\u094b\u0921 \u0915\u0930 \u0938\u0915\u0924\u0947 \u0939\u0948\u0902\u0964",
        }
        return mapping.get(
            status,
            "\u0939\u092e \u0906\u092a\u0915\u0947 \u0905\u092a\u0921\u0947\u091f \u0915\u0947 \u0906\u0927\u093e\u0930 \u092a\u0930 \u0915\u0947\u0938 \u0915\u0940 \u091c\u093e\u0902\u091a \u091c\u093e\u0930\u0940 \u0930\u0916\u0947\u0902\u0917\u0947\u0964",
        )
    if language == "hinglish":
        mapping = {
            "resolved": "Is case par resolution complete ho chuka hai aur timeline mein saved hai.",
            "pending_approval": "Seller review complete hote hi aapko update mil jayega.",
            "rejected": "Agar koi naya proof ho to aap yahan photo attach kar sakte hain.",
        }
        return mapping.get(status, "Aapke update ke saath hum case review aage badha rahe hain.")
    mapping = {
        "resolved": "No further action is needed; the completed outcome remains in your timeline.",
        "pending_approval": "We will notify you as soon as the merchant completes review.",
        "rejected": "If you have new supporting evidence, you can upload it in this thread.",
    }
    return mapping.get(status, "We will continue evaluation using your latest update.")


def _refund_status_detail(
    *,
    case: Case,
    order: Order,
    actions: list[Action],
    policy: PolicySchema,
    language: str,
) -> str:
    succeeded = next((a for a in actions if a.status == "succeeded"), None)
    failed = next((a for a in actions if a.status == "failed"), None)
    amt = format_inr(
        (succeeded.amount_minor if succeeded else None) or order.total_amount,
        order.currency,
    )
    sla = policy.refunds.processing_sla_days
    if succeeded is not None:
        if language == "hi":
            return f"{amt} \u0915\u093e \u092d\u0941\u0917\u0924\u093e\u0928 \u0938\u0924\u094d\u092f\u093e\u092a\u093f\u0924 \u0939\u094b \u091a\u0941\u0915\u093e \u0939\u0948 (\u0938\u0902\u0926\u0930\u094d\u092d {succeeded.external_reference})\u0964"
        if language == "hinglish":
            return f"{amt} ka settlement verified hai (ref {succeeded.external_reference})."
        return f"verified settlement of {amt} is complete (ref {succeeded.external_reference})."
    if case.status == "pending_approval" and failed is not None:
        if language == "hi":
            return "\u092a\u0947\u092e\u0947\u0902\u091f \u0915\u0928\u0947\u0915\u094d\u091f\u0930 \u0938\u0924\u094d\u092f\u093e\u092a\u0928 \u0930\u0941\u0915\u093e \u0939\u0941\u0906 \u0939\u0948; \u0915\u094b\u0908 \u0926\u094b\u0939\u0930\u093e \u091f\u094d\u0930\u093e\u0902\u0938\u092b\u0930 \u0928\u0939\u0940\u0902 \u0939\u0941\u0906 \u0914\u0930 \u0938\u0941\u0930\u0915\u094d\u0937\u093f\u0924 \u0930\u0940\u091f\u094d\u0930\u093e\u0908 \u0916\u0941\u0932\u093e \u0939\u0948\u0964"
        if language == "hinglish":
            return "payment connector verify nahi ho paya; duplicate transfer nahi hua aur safe retry queued hai."
        return "connector verification did not complete yet; no duplicate payout was sent and safe retry is open."
    if case.status == "pending_approval":
        if language == "hi":
            return f"\u0905\u092d\u0940 {amt} \u0915\u0947 \u0932\u093f\u090f \u0938\u0947\u0932\u0930 \u0905\u092a\u094d\u0930\u0942\u0935\u0932 \u092c\u093e\u0915\u0940 \u0939\u0948; \u0905\u092a\u094d\u0930\u0942\u0935\u0932 \u0915\u0947 {sla} \u0926\u093f\u0928\u094b\u0902 \u092e\u0947\u0902 \u092a\u094d\u0930\u094b\u0938\u0947\u0938 \u0939\u094b\u0917\u093e\u0964"
        if language == "hinglish":
            return f"{amt} abhi merchant approval ke liye pending hai; approve hone par {sla} business day(s) mein aayega."
        return f"{amt} is awaiting seller approval; once approved it settles within {sla} business day(s)."
    if case.status == "rejected":
        if language == "hi":
            return "\u092f\u0939 \u0915\u094d\u0932\u0947\u092e \u092a\u0949\u0932\u093f\u0938\u0940 \u0915\u0947 \u0905\u0928\u0941\u0938\u093e\u0930 \u092a\u093e\u0924\u094d\u0930 \u0928\u0939\u0940\u0902 \u092a\u093e\u092f\u093e \u0917\u092f\u093e, \u0907\u0938\u0932\u093f\u090f \u0915\u094b\u0908 \u0930\u093f\u092b\u0902\u0921 \u091c\u093e\u0930\u0940 \u0928\u0939\u0940\u0902 \u0939\u0941\u0906\u0964"
        if language == "hinglish":
            return "ye claim policy rules ke mutabik eligible nahi tha, isliye koi refund release nahi hua hai."
        return "the claim was marked not eligible under policy rules, so no refund has been issued."
    if language == "hi":
        return "\u0915\u0947\u0938 \u0915\u0940 \u091c\u093e\u0902\u091a \u0905\u092d\u0940 \u091a\u0932 \u0930\u0939\u0940 \u0939\u0948\u0964"
    if language == "hinglish":
        return "case abhi review process mein hai."
    return "evaluation is still in progress."


def build_case_slots(
    *,
    case: Case,
    order: Order,
    seller: Seller | None,
    shipment: Shipment | None,
    buyer: Buyer | None,
    policy: PolicySchema,
    reason_summary: str = "",
    proposed_action: str | None = None,
    refund_minor: int | None = None,
    fraud_count: int = 0,
    language: str = "en",
) -> dict[str, Any]:
    """Assemble all template interpolation slots strictly from real database rows."""
    now = datetime.now(UTC)
    delivered_at = _utc(shipment.actual_delivery_date) if shipment else None
    delivered_days_ago = max(0, (now - delivered_at).days) if delivered_at else 0

    promised_dt = _utc(shipment.promised_delivery_date) if shipment else None
    eta_dt = promised_dt
    days_late = max(0, (now - promised_dt).days) if promised_dt and now > promised_dt else 0

    full_name = buyer_display_name(buyer)
    first_name = full_name.split()[0] if full_name else "Customer"
    item_name = order_primary_item_title(order)

    shipping_pin = ""
    if isinstance(order.shipping_address, dict):
        shipping_pin = str(order.shipping_address.get("pincode") or "").strip()

    effective_refund_minor = refund_minor if refund_minor is not None else order.total_amount
    method_label = _refund_method_label(
        proposed_action=proposed_action,
        payment_method=order.payment_method,
        cod_method=policy.refunds.cod_refund_method,
        language=language,
    )
    non_ret = ", ".join(policy.returns.non_returnable_categories) or "none"

    return {
        "first_name": first_name,
        "item_name": item_name,
        "order_number": order.order_number,
        "amount": format_inr(order.total_amount, order.currency),
        "refund_amount": format_inr(effective_refund_minor, order.currency),
        "courier": (shipment.courier_partner if shipment and shipment.courier_partner else "Courier"),
        "awb": (shipment.tracking_number if shipment and shipment.tracking_number else "N/A"),
        "promised_date": promised_dt.date().isoformat() if promised_dt else "N/A",
        "new_eta": eta_dt.date().isoformat() if eta_dt else (promised_dt.date().isoformat() if promised_dt else "N/A"),
        "days_late": days_late,
        "window_days": policy.returns.window_days,
        "delivered_days_ago": delivered_days_ago,
        "seller_name": seller.store_name if seller else "Merchant",
        "policy_ceiling": format_inr(policy.refunds.auto_approve_ceiling_minor, policy.currency),
        "refund_method": method_label,
        "case_ref": case.case_number,
        "shipping_pincode": shipping_pin or "N/A",
        "fraud_count": fraud_count,
        "reason_summary": reason_summary.strip(),
        "order_status": order.order_status,
        "case_status": case.status,
        "processing_sla_days": policy.refunds.processing_sla_days,
        "damage_photo_req": "Yes" if policy.damage_claims.require_photo else "No",
        "damage_days": policy.damage_claims.report_within_days,
        "cod_method": policy.refunds.cod_refund_method.replace("_", " "),
        "non_returnable_list": non_ret,
        "delay_days": policy.delays.notify_after_days_late,
        "next_step": _localized_next_step(case, language),
    }


def _is_non_serviceable_pincode(order: Order, seller: Seller | None) -> bool:
    if seller is None or seller.operations is None:
        return False
    pincodes = getattr(seller.operations, "serviceable_pincodes", None)
    if not isinstance(pincodes, list) or not pincodes:
        return False
    cleaned = [str(p).strip() for p in pincodes if str(p).strip()]
    if "*" in cleaned:
        return False
    if not isinstance(order.shipping_address, dict):
        return False
    pin = str(order.shipping_address.get("pincode") or "").strip()
    if not pin:
        return False
    return bool(cleaned) and pin not in set(cleaned)


def _has_conflicting_shipment_or_narrative(case: Case, shipment: Shipment | None) -> bool:
    narrative = (case.customer_narrative or "").lower()
    if any(k in narrative for k in ("weight", "discrepancy", "conflicting", "scan mismatch")):
        return True
    if shipment is not None:
        raw_events = list(getattr(shipment, "tracking_events_snapshot", None) or [])
        for ev in getattr(shipment, "tracking_events", None) or []:
            raw_events.append(
                {
                    "description": getattr(ev, "description", ""),
                    "status": getattr(ev, "status", ""),
                }
            )
        blob = " ".join(str(x) for x in raw_events).lower()
        if any(k in blob for k in ("weight", "discrepancy", "conflicting", "tamper")):
            return True
    return case.issue_category == "missing_item"


def derive_scenario_key(
    investigation: Investigation,
    decision: DecisionOutcome,
) -> tuple[str, str]:
    """Map real pipeline outcomes deterministically to (scenario_key, stage)."""
    case = investigation.case
    order = investigation.order
    seller = investigation.seller
    result = decision.evaluation
    code = (result.reason_code or "").upper()

    if decision.action_run is not None and not decision.action_run.executed:
        return ("connector_failure", "needs_approval")

    if code in {"SELLER_INACTIVE", "POLICY_MISSING", "POLICY_INVALID", "NO_ACTIVE_POLICY", "POLICY_PARSE_ERROR"}:
        return ("policy_missing_onboarding", "not_eligible")
    if code == "DUPLICATE_CLAIM":
        return ("duplicate_claim", "not_eligible")
    if code in {"RETURN_WINDOW_EXPIRED", "DAMAGE_CLAIM_WINDOW_EXPIRED", "OUTSIDE_RETURN_WINDOW"}:
        return ("return_window_expired", "not_eligible")
    if code in {"NON_RETURNABLE_ITEM", "NON_RETURNABLE_CATEGORY"}:
        return ("non_returnable_item", "not_eligible")
    if code in {"MISSING_DAMAGE_PHOTO", "DAMAGE_PHOTO_MISSING"}:
        return ("damage_needs_photo", "not_eligible")
    if code in {"CANCELLATION_WINDOW_CLOSED", "SHIPMENT_ALREADY_DELIVERED", "CANCELLATION_DISPATCHED"}:
        return ("cancellation_post_shipment", "not_eligible")
    if code in {"DELAY_THRESHOLD_NOT_MET", "DELAY_COMPENSATION_NOT_CONFIGURED", "DELAY_NOT_ELIGIBLE"}:
        return ("delay_threshold_not_met", "not_eligible")
    if code in {"FRAUD_LIMIT_EXCEEDED_ESCALATED", "FRAUD_LIMIT_EXCEEDED"}:
        return ("fraud_threshold_exceeded", "needs_approval")
    if code == "APPROVAL_CEILING_EXCEEDED":
        if _is_non_serviceable_pincode(order, seller):
            return ("non_serviceable_pin", "needs_approval")
        if _has_conflicting_shipment_or_narrative(case, investigation.shipment):
            return ("conflicting_data", "needs_approval")
        return ("above_ceiling_needs_approval", "needs_approval")

    if decision.badge == "executed" or code in {
        "REFUND_ELIGIBLE",
        "RETURN_ELIGIBLE",
        "DELAY_COMPENSATION_ELIGIBLE",
        "CANCELLATION_ELIGIBLE",
        "ELIGIBLE_WITHIN_POLICY",
        "ELIGIBLE_RETURN",
    }:
        if case.issue_category == "delay" or code == "DELAY_COMPENSATION_ELIGIBLE":
            return ("delay_proactive_credit", "executed")
        if case.issue_category == "cancellation" or result.proposed_action == "cancel_order":
            return ("cancellation_pre_shipment", "executed")
        if case.issue_category == "damaged":
            return ("damage_with_photo", "executed")
        if (
            (order.payment_method or "").strip().lower() == "cod"
            or result.proposed_action in {"store_credit", "wallet_credit"}
        ):
            return ("cod_store_credit", "executed")
        if result.proposed_action in {"return", "return_label"}:
            return ("return_eligible", "executed")
        return ("auto_refund_within_ceiling", "executed")

    if decision.badge == "needs_approval":
        return ("generic_needs_approval", "needs_approval")
    return ("generic_not_eligible", "not_eligible")


class ScriptedResponder(LLMClient):
    """LLMClient implementation backed by deterministic multilingual YAML response banks."""

    def _assert_active(self) -> None:
        env = (getattr(settings, "ENV", "development") or "development").strip().lower()
        if env in {"production", "prod", "staging"} or not getattr(settings, "DEMO_MODE", False):
            raise RuntimeError("ScriptedResponder cannot run outside active DEMO_MODE.")

    def compose_resolution_reply(
        self,
        investigation: Investigation,
        decision: DecisionOutcome,
        *,
        turn_index: int = 0,
        db: Session | None = None,
        buyer: Buyer | None = None,
        prior_buyer_messages: list[str] | None = None,
    ) -> str:
        """Compose a deterministic resolution message grounded purely in real DB facts."""
        self._assert_active()
        case = investigation.case
        order = investigation.order
        seller = investigation.seller
        shipment = investigation.shipment

        if buyer is None and db is not None:
            buyer = db.query(Buyer).filter(Buyer.id == case.buyer_id).first()
        if prior_buyer_messages is None and db is not None:
            prior_buyer_messages = [
                m.message
                for m in db.query(CaseMessage)
                .filter(CaseMessage.case_id == case.id, CaseMessage.sender_role == "buyer")
                .order_by(CaseMessage.created_at.asc())
                .all()
            ]

        language = detect_case_language(
            case.customer_narrative,
            preferred_language=getattr(buyer, "preferred_language", "en"),
            prior_buyer_messages=prior_buyer_messages,
        )
        policy = load_active_policy_schema(db, seller)
        refund_minor = decision.evaluation.eligible_amount_minor
        if decision.action_run is not None and decision.action_run.action.amount_minor:
            refund_minor = decision.action_run.action.amount_minor
        elif decision.approval is not None and decision.approval.requested_amount_minor:
            refund_minor = decision.approval.requested_amount_minor

        fraud_count = _count_recent_buyer_refunds(db, case.buyer_id)
        slots = build_case_slots(
            case=case,
            order=order,
            seller=seller,
            shipment=shipment,
            buyer=buyer,
            policy=policy,
            reason_summary=decision.evaluation.reason,
            proposed_action=decision.evaluation.proposed_action,
            refund_minor=refund_minor,
            fraud_count=fraud_count,
            language=language,
        )

        scenario_key, stage = derive_scenario_key(investigation, decision)
        variants = get_scenario_variants(scenario_key, stage, language)
        idx = stable_variant_index(case.id, turn_index, len(variants))
        return sanitize_no_emoji(render_template(variants[idx], slots))

    def compose_triage_question(
        self,
        investigation: Investigation,
        *,
        turn_index: int = 0,
        db: Session | None = None,
        buyer: Buyer | None = None,
        prior_buyer_messages: list[str] | None = None,
    ) -> str:
        """Return localized clarifying question when damaged claim is missing photos."""
        self._assert_active()
        case = investigation.case
        order = investigation.order
        seller = investigation.seller
        shipment = investigation.shipment

        if buyer is None and db is not None:
            buyer = db.query(Buyer).filter(Buyer.id == case.buyer_id).first()

        language = detect_case_language(
            case.customer_narrative,
            preferred_language=getattr(buyer, "preferred_language", "en"),
            prior_buyer_messages=prior_buyer_messages,
        )
        policy = load_active_policy_schema(db, seller)
        slots = build_case_slots(
            case=case,
            order=order,
            seller=seller,
            shipment=shipment,
            buyer=buyer,
            policy=policy,
            language=language,
        )
        variants = get_scenario_variants("damage_needs_photo", "investigating", language)
        idx = stable_variant_index(case.id, turn_index, len(variants))
        return sanitize_no_emoji(render_template(variants[idx], slots))

    async def compose_chat_followup(
        self,
        db: Session,
        *,
        case: Case,
        order: Order,
        seller: Seller | None,
        buyer: Buyer | None,
        shipment: Shipment | None,
        user_text: str,
        turn_index: int,
        prior_buyer_messages: list[str] | None = None,
    ) -> tuple[str, IntentMatch, str]:
        """Route a buyer chat message to a deterministic scripted reply (or live Gemini fallback)."""
        self._assert_active()
        language = detect_case_language(
            user_text,
            preferred_language=getattr(buyer, "preferred_language", "en"),
            prior_buyer_messages=prior_buyer_messages,
        )
        match = classify_intent(user_text)

        policy = load_active_policy_schema(db, seller)
        latest_eval = (
            db.query(PolicyEvaluation)
            .filter(PolicyEvaluation.case_id == case.id)
            .order_by(PolicyEvaluation.evaluated_at.desc())
            .first()
        )
        actions = (
            db.query(Action)
            .filter(Action.case_id == case.id)
            .order_by(Action.created_at.desc())
            .all()
        )

        reason_summary = ""
        proposed_action = "refund"
        refund_minor = order.total_amount
        if latest_eval is not None:
            ev_payload = latest_eval.evaluation_result if isinstance(latest_eval.evaluation_result, dict) else {}
            proposed_action = str(ev_payload.get("proposed_action") or "refund")
            refund_minor = int(ev_payload.get("eligible_amount_minor") or order.total_amount)
            reason_summary = str(latest_eval.explanation or ev_payload.get("reason") or "")
        if not reason_summary and isinstance(case.outcome_details, dict):
            reason_summary = str(case.outcome_details.get("reason") or "")

        slots = build_case_slots(
            case=case,
            order=order,
            seller=seller,
            shipment=shipment,
            buyer=buyer,
            policy=policy,
            reason_summary=reason_summary,
            proposed_action=proposed_action,
            refund_minor=refund_minor,
            fraud_count=_count_recent_buyer_refunds(db, case.buyer_id),
            language=language,
        )
        slots["refund_status_detail"] = _refund_status_detail(
            case=case,
            order=order,
            actions=actions,
            policy=policy,
            language=language,
        )

        if (
            match.intent == "unmatched"
            and getattr(settings, "DEMO_LIVE_FALLBACK", False)
            and getattr(settings, "GEMINI_API_KEY", None)
        ):
            try:
                gemini = GeminiLLMClient(
                    api_key=str(settings.GEMINI_API_KEY),
                    model=getattr(settings, "GEMINI_MODEL", "gemini-3.1-flash-lite-preview"),
                )
                live_reply = await gemini.generate_response(
                    [
                        LLMMessage(
                            role="system",
                            content=(
                                "You are SellerResolve support assistant. Answer using only these "
                                "verified order facts in the same language ("
                                + normalize_language(language)
                                + "). Zero emojis. Order: "
                                + order.order_number
                                + ", status: "
                                + order.order_status
                                + ", case: "
                                + case.case_number
                                + " ("
                                + case.status
                                + ")."
                            ),
                        ),
                        LLMMessage(role="user", content=user_text),
                    ]
                )
                if live_reply.text.strip():
                    return sanitize_no_emoji(live_reply.text.strip()), match, language
            except Exception:
                pass

        variants = get_intent_variants(match.intent, language)
        if match.intent == "unmatched":
            buyer_step = (
                len(prior_buyer_messages)
                if prior_buyer_messages is not None
                else (turn_index // 2)
            )
            idx = (stable_variant_index(case.id, 0, len(variants)) + buyer_step) % len(variants)
        else:
            idx = stable_variant_index(case.id, turn_index, len(variants))
        reply_text = render_template(variants[idx], slots)
        return sanitize_no_emoji(reply_text), match, language

    async def generate_response(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.1,
    ) -> LLMResponse:
        del temperature
        self._assert_active()

        joined = "\n".join(m.content for m in messages)
        system_joined = "\n".join(m.content for m in messages if m.role == "system")

        if "json-only triage agent" in system_joined.lower():
            evidence_match = re.search(r"Evidence submitted:\s*(\d+)\s*file", joined)
            category_match = re.search(r"Issue category:\s*([^\n]+)", joined)
            evidence_count = int(evidence_match.group(1)) if evidence_match else 0
            category = (category_match.group(1).strip().lower() if category_match else "")
            buyer_turns = len(re.findall(r"^Buyer:", joined, flags=re.MULTILINE))

            if category == "damaged" and evidence_count == 0 and buyer_turns <= 1:
                payload = {
                    "decision": "need_more_info",
                    "question": (
                        "Could you please upload a clear photo showing the damaged item and "
                        "outer packaging so we can evaluate your claim immediately?"
                    ),
                    "reasoning": "Damage claims require photo evidence before evaluation.",
                }
            else:
                payload = {
                    "decision": "ready",
                    "question": None,
                    "reasoning": "Sufficient order and complaint details are present for policy evaluation.",
                }
            return LLMResponse(text=json.dumps(payload))

        fallback = FakeLLMClient()
        return await fallback.generate_response(messages)

    async def stream_response(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.1,
    ) -> AsyncGenerator[str, None]:
        res = await self.generate_response(messages, temperature)
        for word in res.text.split(" "):
            yield word + " "
