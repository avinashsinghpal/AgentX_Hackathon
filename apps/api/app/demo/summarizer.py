"""Scripted summarizer for seller approval cards, policies, monitor alerts, and notifications."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from app.demo.language import normalize_language
from app.demo.library import (
    get_notification_template,
    get_summary_variants,
    is_scripted_mode,
    render_template,
)
from app.models.action import Action
from app.models.buyer import Buyer
from app.models.case import ApprovalRequest, Case
from app.models.order import Order
from app.models.seller import Seller
from app.models.shipment import Shipment
from app.schemas.policy import PolicySchema


def format_inr(amount_minor: int | None, currency: str = "INR") -> str:
    """Format minor units with the rupee symbol and Indian digit grouping (e.g. ₹18,990)."""
    minor = amount_minor or 0
    cur = (currency or "INR").upper()
    whole, paise = divmod(abs(minor), 100)
    sign = "-" if minor < 0 else ""

    if cur != "INR":
        return f"{sign}{cur} {whole:,}.{paise:02d}"

    s = str(whole)
    if len(s) > 3:
        last3 = s[-3:]
        rest = s[:-3]
        groups: list[str] = []
        while len(rest) > 2:
            groups.insert(0, rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.insert(0, rest)
        formatted_whole = ",".join(groups) + "," + last3
    else:
        formatted_whole = s

    if paise:
        return f"{sign}\u20b9{formatted_whole}.{paise:02d}"
    return f"{sign}\u20b9{formatted_whole}"


def order_primary_item_title(order: Order) -> str:
    """Extract the primary item title from normalized order_items or legacy items JSON."""
    if getattr(order, "order_items", None):
        first = order.order_items[0]
        if getattr(first, "title", None):
            return str(first.title)
    if getattr(order, "items", None) and isinstance(order.items, list):
        first_item = order.items[0]
        if isinstance(first_item, dict):
            title = first_item.get("title") or first_item.get("product_name")
            if title:
                return str(title)
    return order.order_number


def buyer_display_name(buyer: Buyer | None) -> str:
    """Return buyer full name from the linked User record, or 'Customer'."""
    if buyer is not None and getattr(buyer, "user", None) is not None and buyer.user.full_name:
        return str(buyer.user.full_name).strip()
    return "Customer"


class ScriptedSummarizer:
    """Deterministic template-driven summarizer backed strictly by live DB records."""

    @staticmethod
    def build_approval_summary(
        *,
        approval: ApprovalRequest,
        case: Case,
        order: Order,
        seller: Seller | None,
        buyer: Buyer | None,
        policy: PolicySchema | None,
        shipment: Shipment | None = None,
        recent_refunds_30d: int = 0,
    ) -> dict[str, Any]:
        """Return structured merchant review bullets grounded strictly in real DB fields."""
        requested_action = approval.requested_action or {}
        req_minor = (
            approval.requested_amount_minor
            or requested_action.get("amount_minor")
            or order.total_amount
        )
        req_label = format_inr(req_minor, approval.currency or order.currency)
        ceiling_label = (
            format_inr(policy.refunds.auto_approve_ceiling_minor, policy.currency)
            if policy is not None
            else "N/A"
        )

        active_shipment = shipment
        if active_shipment is None and getattr(order, "shipments", None):
            active_shipment = order.shipments[0]

        delivery_info = f"Order status: {order.order_status}"
        if active_shipment is not None and active_shipment.actual_delivery_date is not None:
            delivered_dt = (
                active_shipment.actual_delivery_date.replace(tzinfo=UTC)
                if active_shipment.actual_delivery_date.tzinfo is None
                else active_shipment.actual_delivery_date.astimezone(UTC)
            )
            days_ago = max(0, (datetime.now(UTC) - delivered_dt).days)
            delivery_info = f"Delivered {days_ago} day(s) ago ({delivered_dt.date().isoformat()})"

        shipping_pin = ""
        if isinstance(order.shipping_address, dict):
            shipping_pin = str(order.shipping_address.get("pincode") or "").strip()

        item_title = order_primary_item_title(order)
        action_name = str(
            requested_action.get("type") or requested_action.get("action") or "refund"
        ).replace("_", " ")

        bullets: list[str] = [
            f"Claim: {case.issue_category.replace('_', ' ')} on {item_title} (Order {order.order_number})",
            f"Requested action: {action_name} of {req_label} (Auto-approve ceiling: {ceiling_label})",
            f"Policy context: {approval.reason}",
            f"Delivery & payment: {delivery_info}; {order.payment_method.upper()}",
            f"Buyer 30-day refund history: {recent_refunds_30d} completed refund(s)",
        ]
        if shipping_pin:
            bullets.append(f"Delivery PIN: {shipping_pin}")

        b_name = buyer_display_name(buyer)
        if seller is not None and seller.store_name:
            headline = f"{case.case_number} | {b_name} | {req_label} for {seller.store_name}"
        else:
            headline = f"{case.case_number} | {req_label}"

        return {
            "headline": headline,
            "bullets": bullets,
            "requested_amount_formatted": req_label,
            "source": "scripted" if is_scripted_mode() else "live",
        }

    @staticmethod
    def summarize_policy(policy: PolicySchema, *, language: str = "en") -> list[str]:
        """Generate plain-language policy bullets from the seller's real PolicySchema."""
        ceiling = format_inr(policy.refunds.auto_approve_ceiling_minor, policy.currency)
        per_day = format_inr(policy.delays.compensation_per_day_minor, policy.currency)
        max_delay = format_inr(policy.delays.max_compensation_minor, policy.currency)
        non_ret = ", ".join(policy.returns.non_returnable_categories) or "none"
        cod_method = policy.refunds.cod_refund_method.replace("_", " ")
        photo_text = "Required" if policy.damage_claims.require_photo else "Optional"

        lang = normalize_language(language)
        if lang == "hi":
            return [
                f"\u0930\u093f\u091f\u0930\u094d\u0928 \u0935\u093f\u0902\u0921\u094b: \u0921\u093f\u0932\u0940\u0935\u0930\u0940 \u0915\u0947 {policy.returns.window_days} \u0926\u093f\u0928",
                f"\u0911\u091f\u094b-\u0905\u092a\u094d\u0930\u0942\u0935\u0932 \u0938\u0940\u092e\u093e: {ceiling} (\u0907\u0938\u0938\u0947 \u090a\u092a\u0930 \u0938\u0947\u0932\u0930 \u0905\u092a\u094d\u0930\u0942\u0935\u0932)",
                f"\u0928\u0949\u0928-\u0930\u093f\u091f\u0930\u094d\u0928\u0947\u092c\u0932 \u0936\u094d\u0930\u0947\u0923\u093f\u092f\u093e\u0902: {non_ret}",
                f"\u0921\u0948\u092e\u0947\u091c \u092b\u094b\u091f\u094b: {photo_text} ({policy.damage_claims.report_within_days} \u0926\u093f\u0928 \u0915\u0947 \u092d\u0940\u0924\u0930 \u0930\u093f\u092a\u094b\u0930\u094d\u091f)",
                f"COD \u0930\u093f\u092b\u0902\u0921 \u092e\u093e\u0927\u094d\u092f\u092e: {cod_method} ({policy.refunds.processing_sla_days} \u0915\u093e\u0930\u094d\u092f \u0926\u093f\u0935\u0938 SLA)",
                f"\u0921\u093f\u0932\u0947 \u0915\u094d\u0930\u0947\u0921\u093f\u091f: {policy.delays.notify_after_days_late} \u0926\u093f\u0928 \u0926\u0947\u0930\u0940 \u0915\u0947 \u092c\u093e\u0926 {per_day}/\u0926\u093f\u0928 (\u0905\u0927\u093f\u0915\u0924\u092e {max_delay})",
                f"\u092b\u094d\u0930\u0949\u0921 \u0938\u0940\u092e\u093e: 30 \u0926\u093f\u0928 \u092e\u0947\u0902 \u0905\u0927\u093f\u0915\u0924\u092e {policy.fraud_checks.max_refunds_per_buyer_per_30_days} \u0930\u093f\u092b\u0902\u0921",
            ]

        return [
            f"Return window: {policy.returns.window_days} days from delivery",
            f"Automated approval ceiling: {ceiling} (above ceiling routes to seller approval)",
            f"Non-returnable exclusions: {non_ret}",
            f"Damage claims: photo {photo_text.lower()}, report within {policy.damage_claims.report_within_days} days",
            f"COD settlement: {cod_method} ({policy.refunds.processing_sla_days}-day processing SLA)",
            f"Transit delay credit: {per_day}/day after {policy.delays.notify_after_days_late} late days (max {max_delay})",
            f"Abuse guardrail: max {policy.fraud_checks.max_refunds_per_buyer_per_30_days} auto-refunds per buyer in 30 days",
        ]

    @staticmethod
    def compose_proactive_delay_message(
        *,
        order: Order,
        shipment: Shipment,
        seller: Seller | None,
        days_late: int,
        compensation_minor: int | None,
        verified: bool,
        language: str = "en",
        variant_seed: int = 0,
    ) -> str:
        """Render scripted proactive delay notification wording from real shipment/action data."""
        summary_key = "proactive_delay_verified" if verified else "proactive_delay_failed"
        variants = get_summary_variants(summary_key, language)
        idx = variant_seed % len(variants)
        promised = (
            shipment.promised_delivery_date.date().isoformat()
            if shipment.promised_delivery_date
            else ""
        )
        slots = {
            "order_number": order.order_number,
            "courier": shipment.courier_partner or "Courier",
            "awb": shipment.tracking_number or "N/A",
            "days_late": days_late,
            "promised_date": promised,
            "seller_name": seller.store_name if seller else "Merchant",
            "refund_amount": format_inr(compensation_minor or 0, order.currency),
        }
        return render_template(variants[idx], slots)

    @staticmethod
    def compose_approval_note(
        *,
        summary_key: str,
        case: Case,
        order: Order,
        seller: Seller,
        reason_summary: str,
        refund_method: str,
        amount_minor: int | None,
        language: str = "en",
        variant_seed: int = 0,
    ) -> str:
        """Render seller approval/rejection timeline note."""
        variants = get_summary_variants(summary_key, language)
        idx = variant_seed % len(variants)
        slots = {
            "case_ref": case.case_number,
            "order_number": order.order_number,
            "seller_name": seller.store_name,
            "reason_summary": reason_summary,
            "refund_method": refund_method.replace("_", " "),
            "refund_amount": format_inr(amount_minor or order.total_amount, order.currency),
        }
        return render_template(variants[idx], slots)

    @staticmethod
    def compose_notification(
        *,
        event_type: str,
        slots: dict[str, Any],
        language: str = "en",
    ) -> tuple[str, str]:
        """Render notification (title, body) from YAML templates."""
        title_tmpl, body_tmpl = get_notification_template(event_type, language)
        return render_template(title_tmpl, slots), render_template(body_tmpl, slots)


def build_action_summary_label(action: Action | None, order: Order) -> str:
    """Human-readable settlement summary string for a verified Action."""
    if action is None:
        return format_inr(order.total_amount, order.currency)
    return format_inr(action.amount_minor or order.total_amount, action.currency or order.currency)
