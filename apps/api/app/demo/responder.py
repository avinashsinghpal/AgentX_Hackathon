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
from typing import TYPE_CHECKING, Any

from app.core.config import settings
from app.services.llm.client import (
    FakeLLMClient,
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


def format_inr(amount_minor: int | None, currency: str = "INR") -> str:
    """Format minor units with Indian digit grouping for INR or standard decimal."""
    minor = amount_minor or 0
    if (currency or "INR").upper() != "INR":
        return f"{currency} {minor / 100:,.2f}"
    whole, paise = divmod(abs(minor), 100)
    sign = "-" if minor < 0 else ""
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
        return f"{sign}INR {formatted_whole}.{paise:02d}"
    return f"{sign}INR {formatted_whole}"


class ScriptedResponder(LLMClient):
    """LLMClient implementation backed by deterministic fact-filled templates."""

    def compose_resolution_reply(
        self,
        investigation: Investigation,
        decision: DecisionOutcome,
        *,
        turn_index: int = 0,
    ) -> str:
        """Compose a deterministic resolution message grounded purely in real DB facts."""
        order = investigation.order
        case = investigation.case
        result = decision.evaluation
        amount_text = format_inr(result.eligible_amount_minor or order.total_amount, order.currency)
        variant_idx = stable_variant_index(case.id, turn_index, 2)

        if decision.badge == "executed":
            action_label = result.proposed_action.replace("_", " ")
            variants = [
                (
                    f"We reviewed order {order.order_number}. {result.reason} "
                    f"Your verified {action_label} of {amount_text} is completed and logged "
                    f"under case {case.case_number}."
                ),
                (
                    f"Investigation for {case.case_number} (order {order.order_number}) is complete. "
                    f"{result.reason} The verified {action_label} of {amount_text} has been "
                    "processed and recorded in the audit ledger."
                ),
            ]
            return sanitize_no_emoji(variants[variant_idx])

        if decision.approval is not None:
            variants = [
                (
                    f"We checked order {order.order_number} for case {case.case_number}. "
                    f"{result.reason} Merchant approval is required before {amount_text} can be "
                    "released, and your request has been queued for review."
                ),
                (
                    f"Thank you for reporting case {case.case_number} on order {order.order_number}. "
                    f"{result.reason} This case is pending seller review for {amount_text}; no "
                    "financial transaction has run yet."
                ),
            ]
            return sanitize_no_emoji(variants[variant_idx])

        if decision.action_run is not None and not decision.action_run.executed:
            variants = [
                (
                    f"We evaluated order {order.order_number} under case {case.case_number}. "
                    f"{result.reason} The payment provider did not verify completion, so no "
                    "charge or payout was finalized and a safe retry is queued."
                ),
                (
                    f"For case {case.case_number} (order {order.order_number}): {result.reason} "
                    "Verification with the payout connector did not succeed, so nothing was "
                    "settled twice and it can be retried safely."
                ),
            ]
            return sanitize_no_emoji(variants[variant_idx])

        variants = [
            (
                f"We reviewed order {order.order_number} for case {case.case_number}. "
                f"{result.reason} Based on the merchant's active policy, no automated payout "
                "was issued."
            ),
            (
                f"Investigation of case {case.case_number} (order {order.order_number}) is complete. "
                f"{result.reason} No financial action was executed under current policy rules."
            ),
        ]
        return sanitize_no_emoji(variants[variant_idx])

    async def generate_response(
        self,
        messages: list[LLMMessage],
        temperature: float = 0.1,
    ) -> LLMResponse:
        del temperature
        env = (getattr(settings, "ENV", "development") or "development").strip().lower()
        if env in {"production", "prod", "staging"} or not getattr(settings, "DEMO_MODE", False):
            raise RuntimeError("ScriptedResponder cannot run outside active DEMO_MODE.")

        joined = "\n".join(m.content for m in messages)
        system_joined = "\n".join(m.content for m in messages if m.role == "system")

        # Support JSON-only triage prompts deterministically when called via generic LLMClient.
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

