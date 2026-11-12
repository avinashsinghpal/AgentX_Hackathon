"""Single resolution service used by every orchestrator path.

The non-streaming chat endpoint and the streaming endpoint call this same
service; policy evaluation, authorization and action execution are never
duplicated per transport.
"""

from __future__ import annotations

import json
import re
import time
from collections.abc import AsyncGenerator
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy.orm import Session

from app.demo.pacing import (
    enrich_step_payload,
    pacing_scale,
    sleep_if_paced,
    step_pause_seconds,
    token_pause_seconds,
    typing_pause_seconds,
)
from app.models.case import ApprovalRequest, Case, CaseMessage
from app.models.order import Order
from app.models.seller import Seller
from app.models.shipment import Shipment
from app.services.actions.service import ActionRun, ActionService
from app.services.approvals import ApprovalService
from app.services.audit import AuditLogService
from app.services.llm.client import LLMClient, LLMMessage, get_llm_client
from app.services.notifications import notify_case_outcome
from app.services.policy.evaluator import CaseEvaluation, PolicyEvaluationService
from app.services.policy.result import Decision, EvaluationResult


class ResolutionError(Exception):
    """Base class for resolution failures."""


class ResolutionCaseNotFoundError(ResolutionError):
    pass


class ResolutionOwnershipError(ResolutionError):
    pass


@dataclass
class Investigation:
    case: Case
    order: Order
    seller: Seller | None
    shipment: Shipment | None
    steps: list[dict[str, Any]]


@dataclass
class DecisionOutcome:
    evaluation: EvaluationResult
    evaluation_id: str | None
    badge: str
    approval: ApprovalRequest | None
    action_run: ActionRun | None
    steps: list[dict[str, Any]]


@dataclass
class TriageOutcome:
    """Result of an LLM triage call that decides readiness to run policy evaluation."""

    ready: bool
    question: str | None  # Only set when ready=False
    reasoning: str


@dataclass
class ResolutionOutcome:
    case: Case
    order: Order
    evaluation: EvaluationResult
    evaluation_id: str | None
    badge: str
    approval: ApprovalRequest | None
    action_run: ActionRun | None
    steps: list[dict[str, Any]]
    explanation: str
    message: CaseMessage | None


def _utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt.replace(tzinfo=UTC) if dt.tzinfo is None else dt.astimezone(UTC)


def _money(amount_minor: int | None) -> str:
    return f"{(amount_minor or 0) / 100:.2f}"


class ResolutionService:
    def __init__(
        self,
        llm_client: LLMClient | None = None,
        evaluation_service: PolicyEvaluationService | None = None,
        action_service: ActionService | None = None,
        approval_service: ApprovalService | None = None,
    ) -> None:
        self.llm = llm_client or get_llm_client()
        self.evaluations = evaluation_service or PolicyEvaluationService()
        self.actions = action_service or ActionService()
        self.approvals = approval_service or ApprovalService(self.actions)

    # ---------------------------------------------------------------- investigate
    def investigate(self, db: Session, case_id: str) -> Investigation:
        case = db.query(Case).filter(Case.id == case_id).first()
        if case is None:
            raise ResolutionCaseNotFoundError(f"Case {case_id} not found")

        order = db.query(Order).filter(Order.id == case.order_id).first()
        if order is None:
            raise ResolutionCaseNotFoundError(f"Order {case.order_id} not found")

        if order.seller_id != case.seller_id:
            raise ResolutionOwnershipError(
                "The case and its order belong to different sellers; refusing to resolve."
            )
        if order.buyer_id is not None and order.buyer_id != case.buyer_id:
            raise ResolutionOwnershipError(
                "The case buyer does not match the order buyer; refusing to resolve."
            )

        seller = db.query(Seller).filter(Seller.id == case.seller_id).first()
        shipment = (
            db.query(Shipment)
            .filter(Shipment.order_id == order.id)
            .order_by(Shipment.created_at.desc())
            .first()
        )

        now_iso = datetime.now(UTC).isoformat()
        t0 = time.perf_counter()
        order_step = enrich_step_payload(
            {
                "tool_name": "lookup_order",
                "tool_args": {"order_number": order.order_number},
                "outcome": (
                    f"Retrieved order {order.order_number}. Status: {order.order_status}, "
                    f"Payment: {order.payment_status}, Amount: {order.currency} "
                    f"{_money(order.total_amount)}"
                ),
                "timestamp": now_iso,
            },
            duration_ms=int((time.perf_counter() - t0) * 1000) or 14,
        )

        t1 = time.perf_counter()
        shipment_step = enrich_step_payload(
            {
                "tool_name": "lookup_shipment",
                "tool_args": {"order_number": order.order_number},
                "outcome": (
                    f"Courier: {shipment.courier_partner}, Status: {shipment.status}"
                    if shipment
                    else "No shipment record is available for this order."
                ),
                "timestamp": now_iso,
            },
            duration_ms=int((time.perf_counter() - t1) * 1000) or 18,
        )

        steps: list[dict[str, Any]] = [order_step, shipment_step]

        # Only include delivery coverage step when seller restricts serviceable pincodes
        if (
            seller is not None
            and seller.operations is not None
            and isinstance(seller.operations.serviceable_pincodes, list)
            and seller.operations.serviceable_pincodes
            and "*" not in [str(p).strip() for p in seller.operations.serviceable_pincodes]
            and isinstance(order.shipping_address, dict)
            and order.shipping_address.get("pincode")
        ):
            pin = str(order.shipping_address.get("pincode")).strip()
            allowed = {str(p).strip() for p in seller.operations.serviceable_pincodes if str(p).strip()}
            covered = pin in allowed
            steps.append(
                enrich_step_payload(
                    {
                        "tool_name": "check_delivery_coverage",
                        "tool_args": {"pincode": pin},
                        "outcome": (
                            f"PIN {pin} is within serviceable zone."
                            if covered
                            else f"PIN {pin} sits outside automated reverse-pickup zone."
                        ),
                        "timestamp": now_iso,
                    },
                    duration_ms=11,
                )
            )

        return Investigation(case=case, order=order, seller=seller, shipment=shipment, steps=steps)

    # ------------------------------------------------------------------- triage
    async def triage_case(self, db: Session, case_id: str) -> TriageOutcome:
        """Ask the LLM whether we have enough information to run policy evaluation.

        Returns TriageOutcome(ready=True) if Gemini determines the complaint is
        clear enough to decide immediately.  Returns TriageOutcome(ready=False,
        question=...) when the agent needs to ask the buyer a clarifying question
        before running the deterministic policy engine.
        """
        investigation = self.investigate(db, case_id)
        case = investigation.case
        order = investigation.order

        # Build the full chat history so the LLM has context from previous turns.
        prior_messages = (
            db.query(CaseMessage)
            .filter(CaseMessage.case_id == case_id)
            .order_by(CaseMessage.created_at.asc())
            .all()
        )

        triage_fn = getattr(self.llm, "compose_triage_question", None)
        if callable(triage_fn):
            already_asked_triage = any(
                m.sender_role == "agent" and m.decision_badge == "investigating"
                for m in prior_messages
            )
            buyer_msgs = [m.message for m in prior_messages if m.sender_role == "buyer"]
            if (
                (case.issue_category or "").strip().lower() == "damaged"
                and not (case.evidence_urls or [])
                and not already_asked_triage
            ):
                question = str(
                    triage_fn(
                        investigation,
                        turn_index=len(prior_messages),
                        db=db,
                        prior_buyer_messages=buyer_msgs,
                    )
                ).strip()
                return TriageOutcome(
                    ready=False,
                    question=question,
                    reasoning="Damage claims require photo evidence before evaluation.",
                )
            return TriageOutcome(
                ready=True,
                question=None,
                reasoning="Sufficient order and complaint details are present for policy evaluation.",
            )

        history_lines: list[str] = []
        for m in prior_messages:
            role_label = "Buyer" if m.sender_role == "buyer" else "Agent"
            history_lines.append(f"{role_label}: {m.message}")
        conversation_block = "\n".join(history_lines) if history_lines else "(none)"

        # Summarise the known order/shipment facts for context.
        delivery_date_str = (
            investigation.shipment.actual_delivery_date.isoformat()
            if investigation.shipment and investigation.shipment.actual_delivery_date
            else "unknown"
        )
        shipment_status = (
            investigation.shipment.status if investigation.shipment else "no_shipment"
        )
        order_amount = f"{order.currency} {_money(order.total_amount)}"

        # Category-specific requirements the LLM should know about.
        category_hints: dict[str, str] = {
            "damaged": (
                "Damage claims require: (1) photographic evidence of the damage and outer "
                "packaging, (2) the damage must have been reported within 2 days of delivery."
            ),
            "defective": (
                "Defective product claims benefit from a description of the exact defect "
                "and, where possible, a photo or video demonstrating the fault."
            ),
            "wrong_item": (
                "Wrong item claims require confirmation of what was ordered versus what "
                "was received, and ideally a photo of the received item."
            ),
            "missing_item": (
                "Missing item claims should specify which item(s) are missing from the "
                "package, particularly for multi-item orders."
            ),
            "return": (
                "Return requests are straightforward if the item is within the return "
                "window and not a non-returnable category."
            ),
            "delay": (
                "Delay claims can be evaluated automatically from the shipment tracking "
                "record; no additional buyer information is typically needed."
            ),
            "cancellation": (
                "Cancellation is straightforward if the order has not yet shipped; "
                "no additional buyer information is typically needed."
            ),
        }
        category = case.issue_category or "unknown"
        category_requirement = category_hints.get(
            category,
            "Evaluate whether the buyer's narrative provides enough detail to make a decision.",
        )

        triage_prompt = f"""You are the triage agent for SellerResolve, an autonomous dispute resolution platform.

Your sole job is to decide whether we have ENOUGH INFORMATION to run a deterministic policy evaluation right now, or whether we need to ask the buyer one more clarifying question first.

== COMPLAINT DETAILS ==
Issue category: {category}
Customer narrative: "{case.customer_narrative}"
Order number: {order.order_number}
Order amount: {order_amount}
Order status: {order.order_status}
Delivery date: {delivery_date_str}
Shipment status: {shipment_status}
Evidence submitted: {len(case.evidence_urls or [])} file(s)

== CONVERSATION HISTORY ==
{conversation_block}

== POLICY REQUIREMENTS FOR THIS CATEGORY ==
{category_requirement}

== YOUR TASK ==
Decide: do we have enough information RIGHT NOW to evaluate the claim?

Respond with ONLY valid JSON in this exact schema:
{{
  "decision": "ready" | "need_more_info",
  "question": "<single concise question to ask the buyer, only when decision is need_more_info, otherwise null>",
  "reasoning": "<one sentence explaining your decision>"
}}

Rules:
- "ready" means: the complaint narrative + evidence is sufficient to run the policy rules.
- "need_more_info" means: a critical piece of information is missing that would change the outcome.
- Ask at most ONE question per turn. Make it specific and actionable.
- If the buyer has already answered a previous clarifying question, lean toward "ready" unless something critical is still missing.
- For delay and cancellation categories, almost always say "ready" because those are evaluated from system data.
- Do NOT ask for information that is already present in the conversation history.
- Zero emojis in your response."""

        messages = [
            LLMMessage(role="system", content="You are a JSON-only triage agent. Output only valid JSON."),
            LLMMessage(role="user", content=triage_prompt),
        ]

        try:
            response = await self.llm.generate_response(messages, temperature=0.0)
            raw = (response.text or "").strip()
            # Strip markdown code fences if present.
            raw = re.sub(r"^```(?:json)?\s*", "", raw)
            raw = re.sub(r"\s*```$", "", raw)
            parsed = json.loads(raw)
            decision = parsed.get("decision", "ready")
            question = parsed.get("question") or None
            reasoning = parsed.get("reasoning", "")

            if decision == "need_more_info" and question:
                return TriageOutcome(ready=False, question=question, reasoning=reasoning)
            return TriageOutcome(ready=True, question=None, reasoning=reasoning)

        except Exception:
            # If triage fails for any reason (network, parse error, etc.),
            # default to "ready" so the user always gets a resolution response.
            return TriageOutcome(
                ready=True,
                question=None,
                reasoning="Triage unavailable; proceeding with policy evaluation.",
            )

    # --------------------------------------------------------------------- decide
    def decide(
        self,
        db: Session,
        investigation: Investigation,
        *,
        now: datetime | None = None,
        actor_role: str = "agent",
        actor_id: str | None = None,
    ) -> DecisionOutcome:
        case = investigation.case
        order = investigation.order
        evaluated_at = now or datetime.now(UTC)

        evaluation: CaseEvaluation = self.evaluations.evaluate_case(
            db, case, now=evaluated_at, persist=True
        )
        result = evaluation.result
        record_id = evaluation.record.id if evaluation.record is not None else None

        steps: list[dict[str, Any]] = [
            {
                "tool_name": "evaluate_policy_rules",
                "tool_args": {
                    "category": case.issue_category,
                    "amount_minor": result.eligible_amount_minor,
                    "policy_version": result.policy_version,
                },
                "outcome": f"Decision: {result.decision.value.upper()}. {result.reason}",
                "timestamp": evaluated_at.isoformat(),
            }
        ]

        approval: ApprovalRequest | None = None
        action_run: ActionRun | None = None

        if result.decision is Decision.NOT_ELIGIBLE:
            case.status = "rejected"
            case.decision = "not_eligible"
            case.resolved_at = evaluated_at
            case.outcome_details = {
                "rejected": True,
                "reason": result.reason,
                "reason_code": result.reason_code,
                "policy_version": result.policy_version,
                "evaluation_id": record_id,
            }
            AuditLogService.log_action(
                db=db,
                action="resolution.rejected",
                actor_role=actor_role,
                actor_id=actor_id,
                seller_id=case.seller_id,
                case_id=case.id,
                payload={
                    "order_number": order.order_number,
                    "reason": result.reason,
                    "reason_code": result.reason_code,
                    "policy_version": result.policy_version,
                },
                commit=False,
            )
            db.commit()
            badge = "not_eligible"
            steps.append(
                {
                    "tool_name": "verify_action_outcome",
                    "tool_args": {"action": "none"},
                    "outcome": "No operational action was executed: the claim is not eligible.",
                    "timestamp": evaluated_at.isoformat(),
                }
            )

        elif result.decision in {Decision.NEEDS_APPROVAL, Decision.MANUAL_REVIEW}:
            approval = self.approvals.request_for_evaluation(
                db,
                case=case,
                evaluation=result,
                evaluation_id=record_id,
                now=evaluated_at,
            )
            badge = "needs_approval"
            steps.append(
                {
                    "tool_name": "verify_action_outcome",
                    "tool_args": {"action": result.proposed_action},
                    "outcome": (
                        "Escalated for seller approval. No financial action was executed; "
                        "execution requires an approved request and provider verification."
                    ),
                    "timestamp": evaluated_at.isoformat(),
                }
            )

        else:
            action_run = self.actions.execute_for_case(
                db,
                case=case,
                order=order,
                evaluation=result,
                actor_role=actor_role,
                actor_id=actor_id,
                policy_evaluation_id=record_id,
            )
            if action_run.executed:
                badge = "executed"
                steps.append(
                    {
                        "tool_name": "verify_action_outcome",
                        "tool_args": {"action": result.proposed_action},
                        "outcome": (
                            f"Action {result.proposed_action} executed and verified "
                            f"(provider reference {action_run.action.external_reference})."
                        ),
                        "timestamp": evaluated_at.isoformat(),
                    }
                )
            else:
                badge = "needs_approval"
                steps.append(
                    {
                        "tool_name": "verify_action_outcome",
                        "tool_args": {"action": result.proposed_action},
                        "outcome": (
                            f"Action {result.proposed_action} could not be verified "
                            f"({action_run.reason or action_run.status}). No financial action "
                            "was recorded as completed; it can be retried safely."
                        ),
                        "timestamp": evaluated_at.isoformat(),
                    }
                )

        db.refresh(case)
        return DecisionOutcome(
            evaluation=result,
            evaluation_id=record_id,
            badge=badge,
            approval=approval,
            action_run=action_run,
            steps=steps,
        )

    # -------------------------------------------------------------------- explain
    def build_messages(
        self,
        investigation: Investigation,
        decision: DecisionOutcome,
    ) -> list[LLMMessage]:
        case = investigation.case
        order = investigation.order
        result = decision.evaluation
        checks = "; ".join(
            f"{check.check}={check.passed}" + (f" ({check.reason_code})" if check.reason_code else "")
            for check in result.checks
        )

        facts = f"""
Verified facts (authoritative, produced by the deterministic backend):
- Order: {order.order_number}
- Order amount: {order.currency} {_money(order.total_amount)}
- Payment method: {order.payment_method}; payment status: {order.payment_status}
- Issue category: {case.issue_category}
- Seller status: {investigation.seller.status if investigation.seller else 'unknown'}
- Policy version: {result.policy_version}
- Policy decision: {result.decision.value}
- Reason code: {result.reason_code}
- Deterministic reason: {result.reason}
- Eligible amount: {order.currency} {_money(result.eligible_amount_minor)}
- Proposed action: {result.proposed_action}
- Backend outcome badge: {decision.badge}
- Checks: {checks}

Customer statement: "{case.customer_narrative}"

Write a clear, factual, reassuring response. Explain the exact outcome and next steps.
Never include emojis. Quote the exact amounts and only the facts above. Do not invent
policy exceptions, do not change the decision, and do not promise any amount that is not
listed here.
"""
        return [
            LLMMessage(role="system", content="Quote exact numbers. Zero emojis."),
            LLMMessage(role="user", content=facts),
        ]

    def fallback_explanation(
        self,
        investigation: Investigation,
        decision: DecisionOutcome,
    ) -> str:
        order = investigation.order
        result = decision.evaluation

        if decision.badge == "executed":
            return (
                f"We reviewed order {order.order_number}. {result.reason} "
                f"The {result.proposed_action.replace('_', ' ')} of {order.currency} "
                f"{_money(result.eligible_amount_minor)} has been executed and verified by our "
                "provider. The resolution is complete and recorded in the audit trail."
            )

        if decision.approval is not None:
            return (
                f"We reviewed order {order.order_number}. {result.reason} "
                f"This request requires merchant approval before any amount of {order.currency} "
                f"{_money(result.eligible_amount_minor)} can be issued. The request has been sent "
                "to the merchant; no financial action has been executed yet."
            )

        if decision.action_run is not None and not decision.action_run.executed:
            return (
                f"We reviewed order {order.order_number}. {result.reason} "
                "The operational action could not be verified, so no financial action was "
                "recorded as completed. It can be retried safely without duplicating a refund."
            )

        return (
            f"We reviewed order {order.order_number}. {result.reason} "
            "No financial action has been taken on this request."
        )

    async def explain(
        self,
        investigation: Investigation,
        decision: DecisionOutcome,
        *,
        turn_index: int = 0,
        db: Session | None = None,
    ) -> str:
        compose_fn = getattr(self.llm, "compose_resolution_reply", None)
        if callable(compose_fn):
            return str(compose_fn(investigation, decision, turn_index=turn_index, db=db)).strip()

        messages = self.build_messages(investigation, decision)
        try:
            response = await self.llm.generate_response(messages)
            text = (response.text or "").strip()
            return text or self.fallback_explanation(investigation, decision)
        except Exception:
            # A generation failure must never roll back or alter the verified
            # policy decision or an already-completed action.
            return self.fallback_explanation(investigation, decision)

    def _message_source(self) -> str:
        if callable(getattr(self.llm, "compose_resolution_reply", None)):
            return "scripted"
        return "live"

    # -------------------------------------------------------------------- resolve
    async def resolve_case(
        self,
        db: Session,
        case_id: str,
        *,
        now: datetime | None = None,
        actor_role: str = "agent",
        actor_id: str | None = None,
        persist_message: bool = True,
    ) -> ResolutionOutcome:
        investigation = self.investigate(db, case_id)
        decision = self.decide(
            db, investigation, now=now, actor_role=actor_role, actor_id=actor_id
        )
        turn_index = db.query(CaseMessage).filter(CaseMessage.case_id == case_id).count()
        explanation = await self.explain(investigation, decision, turn_index=turn_index, db=db)

        message: CaseMessage | None = None
        if persist_message:
            message = CaseMessage(
                case_id=investigation.case.id,
                sender_role="agent",
                message=explanation,
                tool_calls=investigation.steps + decision.steps,
                decision_badge=decision.badge,
                source=self._message_source(),
            )
            db.add(message)
            notify_case_outcome(
                db,
                case=investigation.case,
                order=investigation.order,
                seller=investigation.seller,
                badge=decision.badge,
                evaluation=decision.evaluation,
                approval=decision.approval,
                shipment=investigation.shipment,
                commit=False,
            )
            db.commit()
            db.refresh(message)

        return ResolutionOutcome(
            case=investigation.case,
            order=investigation.order,
            evaluation=decision.evaluation,
            evaluation_id=decision.evaluation_id,
            badge=decision.badge,
            approval=decision.approval,
            action_run=decision.action_run,
            steps=investigation.steps + decision.steps,
            explanation=explanation,
            message=message,
        )

    async def stream_case(
        self,
        db: Session,
        case_id: str,
        *,
        now: datetime | None = None,
        actor_role: str = "agent",
        actor_id: str | None = None,
    ) -> AsyncGenerator[dict[str, Any], None]:
        investigation = self.investigate(db, case_id)
        if pacing_scale() > 0:
            yield {"event": "typing", "data": {"active": True}}
            await sleep_if_paced(typing_pause_seconds(case_id))

        step_idx = 0
        for step in investigation.steps:
            enriched = enrich_step_payload(step)
            yield {"event": "investigation_step", "data": enriched}
            await sleep_if_paced(step_pause_seconds(step_idx, case_id))
            step_idx += 1

        decision = self.decide(
            db, investigation, now=now, actor_role=actor_role, actor_id=actor_id
        )

        yield {"event": "investigation_step", "data": enrich_step_payload(decision.steps[0])}
        await sleep_if_paced(step_pause_seconds(step_idx, case_id))
        step_idx += 1

        yield {"event": "decision_badge", "data": {"badge": decision.badge}}
        if len(decision.steps) > 1:
            yield {"event": "investigation_step", "data": enrich_step_payload(decision.steps[1])}
            await sleep_if_paced(step_pause_seconds(step_idx, case_id))

        turn_index = db.query(CaseMessage).filter(CaseMessage.case_id == case_id).count()
        compose_fn = getattr(self.llm, "compose_resolution_reply", None)
        full_text = ""
        if callable(compose_fn):
            full_text = str(compose_fn(investigation, decision, turn_index=turn_index, db=db)).strip()
            words = [w for w in full_text.split(" ") if w]
            for w_idx, word in enumerate(words):
                token = word + (" " if w_idx < len(words) - 1 else "")
                yield {"event": "agent_token", "data": {"token": token}}
                await sleep_if_paced(token_pause_seconds(token, case_id, w_idx))
        else:
            messages = self.build_messages(investigation, decision)
            try:
                async for token in self.llm.stream_response(messages):
                    full_text += token
                    yield {"event": "agent_token", "data": {"token": token}}
            except Exception:
                full_text = ""

        if not full_text.strip():
            fallback = self.fallback_explanation(investigation, decision)
            full_text = fallback
            words = [w for w in fallback.split(" ") if w]
            for w_idx, word in enumerate(words):
                token = word + (" " if w_idx < len(words) - 1 else "")
                yield {"event": "agent_token", "data": {"token": token}}
                await sleep_if_paced(token_pause_seconds(token, case_id, w_idx))

        enriched_steps = [enrich_step_payload(s) for s in (investigation.steps + decision.steps)]
        message = CaseMessage(
            case_id=investigation.case.id,
            sender_role="agent",
            message=full_text.strip(),
            tool_calls=enriched_steps,
            decision_badge=decision.badge,
            source=self._message_source(),
        )
        db.add(message)
        notify_case_outcome(
            db,
            case=investigation.case,
            order=investigation.order,
            seller=investigation.seller,
            badge=decision.badge,
            evaluation=decision.evaluation,
            approval=decision.approval,
            shipment=investigation.shipment,
            commit=False,
        )
        db.commit()
        db.refresh(message)

        yield {
            "event": "done",
            "data": {
                "message_id": message.id,
                "case_status": investigation.case.status,
                "decision_badge": decision.badge,
                "source": getattr(message, "source", "live"),
            },
        }
