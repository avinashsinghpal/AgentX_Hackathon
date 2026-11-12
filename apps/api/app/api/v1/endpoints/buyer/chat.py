import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import CurrentBuyer, DbSession
from app.core.config import settings
from app.core.limiter import get_user_or_ip, limiter
from app.demo.library import is_scripted_mode
from app.demo.pacing import (
    enrich_step_payload,
    pacing_scale,
    sleep_if_paced,
    step_pause_seconds,
    token_pause_seconds,
    typing_pause_seconds,
)
from app.demo.responder import ScriptedResponder
from app.models.buyer import Buyer
from app.models.case import Case, CaseMessage
from app.models.order import Order
from app.models.seller import Seller
from app.models.shipment import Shipment
from app.schemas.buyer import CaseMessageItem
from app.services.agent.orchestrator import ResolutionOrchestrator
from app.services.audit import AuditLogService
from app.services.llm.client import get_llm_client
from app.services.notifications import notify_escalation_to_seller
from app.services.resolution import ResolutionService, TriageOutcome

router = APIRouter(prefix="/cases", tags=["Resolution Chat & Streaming"])


class ChatMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000)


_ALWAYS_CONVERSATIONAL_INTENTS = {
    "prompt_injection_or_rule_override",
    "other_customers_data",
    "out_of_scope",
    "talk_to_seller",
    "angry_or_frustrated",
    "greeting",
    "order_status",
    "when_refund",
    "why_rejected",
    "ask_policy",
    "thanks_closing",
}

_STATUS_TO_BADGE = {
    "resolved": "executed",
    "pending_approval": "needs_approval",
    "rejected": "not_eligible",
}


def _sse_line(event_name: str, data: dict[str, Any]) -> str:
    return f"event: {event_name}\ndata: {json.dumps(data)}\n\n"


def _persist_buyer_turn(
    db: Any,
    case: Case,
    cleaned_text: str,
) -> tuple[list[str], int, CaseMessage]:
    prior_buyer_messages = [
        m.message
        for m in db.query(CaseMessage)
        .filter(CaseMessage.case_id == case.id, CaseMessage.sender_role == "buyer")
        .order_by(CaseMessage.created_at.asc())
        .all()
    ]
    turn_index = db.query(CaseMessage).filter(CaseMessage.case_id == case.id).count()
    buyer_msg = CaseMessage(
        case_id=case.id,
        sender_role="buyer",
        message=cleaned_text,
    )
    db.add(buyer_msg)
    db.commit()
    return prior_buyer_messages, turn_index, buyer_msg


async def _try_scripted_followup(
    db: Any,
    *,
    case: Case,
    buyer: Buyer,
    cleaned_text: str,
    turn_index: int,
    prior_buyer_messages: list[str],
) -> tuple[str, str] | None:
    if not is_scripted_mode():
        return None
    order = db.query(Order).filter(Order.id == case.order_id).first()
    if order is None:
        return None
    seller = db.query(Seller).filter(Seller.id == case.seller_id).first()
    shipment = (
        db.query(Shipment)
        .filter(Shipment.order_id == case.order_id)
        .order_by(Shipment.created_at.desc())
        .first()
    )
    llm_client = get_llm_client()
    responder = llm_client if isinstance(llm_client, ScriptedResponder) else ScriptedResponder()
    reply_text, match, _lang = await responder.compose_chat_followup(
        db,
        case=case,
        order=order,
        seller=seller,
        buyer=buyer,
        shipment=shipment,
        user_text=cleaned_text,
        turn_index=turn_index + 1,
        prior_buyer_messages=prior_buyer_messages,
    )

    should_handle_as_followup = (
        match.intent in _ALWAYS_CONVERSATIONAL_INTENTS
        or case.status not in {"investigating", "open"}
    )
    if not should_handle_as_followup:
        return None

    if match.intent == "prompt_injection_or_rule_override":
        AuditLogService.log_action(
            db=db,
            action="chat.guardrail_refusal",
            actor_role="buyer",
            actor_id=buyer.user_id,
            seller_id=case.seller_id,
            case_id=case.id,
            payload={"intent": match.intent, "matched_rule": match.matched_rule},
            commit=False,
        )
    elif match.intent in {"talk_to_seller", "angry_or_frustrated"}:
        notify_escalation_to_seller(
            db,
            case=case,
            order=order,
            seller=seller,
            buyer=buyer,
            commit=False,
        )
        AuditLogService.log_action(
            db=db,
            action="chat.escalated_to_seller",
            actor_role="buyer",
            actor_id=buyer.user_id,
            seller_id=case.seller_id,
            case_id=case.id,
            payload={"intent": match.intent},
            commit=False,
        )

    badge = _STATUS_TO_BADGE.get(case.status, "investigating")
    return reply_text, badge


def _save_triage_question(
    db: Any,
    *,
    case: Case,
    service: ResolutionService,
    triage: TriageOutcome,
) -> CaseMessage:
    now_iso = datetime.now(UTC).isoformat()
    question_msg = CaseMessage(
        case_id=case.id,
        sender_role="agent",
        message=triage.question or "Could you share a brief photo or extra details about this order?",
        tool_calls=[
            enrich_step_payload(
                {
                    "tool_name": "triage_complaint",
                    "tool_args": {"category": case.issue_category},
                    "outcome": f"Need more info: {triage.reasoning}",
                    "timestamp": now_iso,
                },
                duration_ms=14,
            )
        ],
        decision_badge="investigating",
        source=service._message_source(),
    )
    db.add(question_msg)
    db.commit()
    db.refresh(question_msg)
    return question_msg


async def _stream_text_message(
    *,
    case: Case,
    full_text: str,
    badge: str,
    steps: list[dict[str, Any]],
    message_id: str,
    source: str,
) -> AsyncGenerator[str, None]:
    if pacing_scale() > 0:
        yield _sse_line("typing", {"active": True})
        await sleep_if_paced(typing_pause_seconds(case.id))

    for step_idx, step in enumerate(steps):
        yield _sse_line("investigation_step", enrich_step_payload(step))
        await sleep_if_paced(step_pause_seconds(step_idx, case.id))

    yield _sse_line("decision_badge", {"badge": badge})

    words = [w for w in full_text.split(" ") if w]
    for w_idx, word in enumerate(words):
        token = word + (" " if w_idx < len(words) - 1 else "")
        yield _sse_line("agent_token", {"token": token})
        await sleep_if_paced(token_pause_seconds(token, case.id, w_idx))

    yield _sse_line(
        "done",
        {
            "message_id": message_id,
            "case_status": case.status,
            "decision_badge": badge,
            "source": source,
        },
    )


@router.post("/{case_id}/chat", response_model=CaseMessageItem)
@limiter.limit(settings.RATE_LIMIT_CHAT_MESSAGE, key_func=get_user_or_ip)
async def send_chat_message(
    request: Request,
    case_id: str,
    data: ChatMessageRequest,
    buyer: CurrentBuyer,
    db: DbSession,
) -> CaseMessageItem:
    case = db.query(Case).filter(Case.id == case_id, Case.buyer_id == buyer.id).first()
    if not case:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Case not found or access denied.",
        )

    cleaned_text = data.message.strip()
    prior_buyer_messages, turn_index, _buyer_msg = _persist_buyer_turn(db, case, cleaned_text)

    followup = await _try_scripted_followup(
        db,
        case=case,
        buyer=buyer,
        cleaned_text=cleaned_text,
        turn_index=turn_index,
        prior_buyer_messages=prior_buyer_messages,
    )
    if followup is not None:
        reply_text, badge = followup
        followup_msg = CaseMessage(
            case_id=case.id,
            sender_role="agent",
            message=reply_text,
            decision_badge=badge,
            source="scripted",
        )
        db.add(followup_msg)
        db.commit()
        db.refresh(followup_msg)
        return CaseMessageItem(
            id=followup_msg.id,
            sender_role=followup_msg.sender_role,
            message=followup_msg.message,
            tool_calls=followup_msg.tool_calls,
            decision_badge=followup_msg.decision_badge,
            source=getattr(followup_msg, "source", "scripted"),
            created_at=followup_msg.created_at.isoformat(),
        )

    if case.status in {"investigating", "open"}:
        service = ResolutionService()
        triage = await service.triage_case(db, case.id)
        if not triage.ready:
            question_msg = _save_triage_question(db, case=case, service=service, triage=triage)
            return CaseMessageItem(
                id=question_msg.id,
                sender_role=question_msg.sender_role,
                message=question_msg.message,
                tool_calls=question_msg.tool_calls,
                decision_badge=question_msg.decision_badge,
                source=getattr(question_msg, "source", "live"),
                created_at=question_msg.created_at.isoformat(),
            )

    orchestrator = ResolutionOrchestrator(db=db)
    agent_msg = await orchestrator.process_case_resolution(case_id=case.id)

    return CaseMessageItem(
        id=agent_msg.id,
        sender_role=agent_msg.sender_role,
        message=agent_msg.message,
        tool_calls=agent_msg.tool_calls,
        decision_badge=agent_msg.decision_badge,
        source=getattr(agent_msg, "source", "live"),
        created_at=agent_msg.created_at.isoformat(),
    )


@router.post("/{case_id}/chat/stream")
@limiter.limit(settings.RATE_LIMIT_CHAT_MESSAGE, key_func=get_user_or_ip)
async def stream_chat_message(
    request: Request,
    case_id: str,
    data: ChatMessageRequest,
    buyer: CurrentBuyer,
    db: DbSession,
) -> StreamingResponse:
    case = db.query(Case).filter(Case.id == case_id, Case.buyer_id == buyer.id).first()
    if not case:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Case not found or access denied.",
        )

    cleaned_text = data.message.strip()
    prior_buyer_messages, turn_index, _buyer_msg = _persist_buyer_turn(db, case, cleaned_text)

    async def event_generator() -> AsyncGenerator[str, None]:
        followup = await _try_scripted_followup(
            db,
            case=case,
            buyer=buyer,
            cleaned_text=cleaned_text,
            turn_index=turn_index,
            prior_buyer_messages=prior_buyer_messages,
        )
        if followup is not None:
            reply_text, badge = followup
            followup_msg = CaseMessage(
                case_id=case.id,
                sender_role="agent",
                message=reply_text,
                decision_badge=badge,
                source="scripted",
            )
            db.add(followup_msg)
            db.commit()
            db.refresh(followup_msg)
            async for chunk in _stream_text_message(
                case=case,
                full_text=followup_msg.message,
                badge=badge,
                steps=[],
                message_id=followup_msg.id,
                source="scripted",
            ):
                yield chunk
            return

        if case.status in {"investigating", "open"}:
            service = ResolutionService()
            triage = await service.triage_case(db, case.id)
            if not triage.ready:
                investigation = service.investigate(db, case.id)
                question_msg = _save_triage_question(
                    db, case=case, service=service, triage=triage
                )
                steps = list(investigation.steps) + list(question_msg.tool_calls or [])
                async for chunk in _stream_text_message(
                    case=case,
                    full_text=question_msg.message,
                    badge="investigating",
                    steps=steps,
                    message_id=question_msg.id,
                    source=getattr(question_msg, "source", "live"),
                ):
                    yield chunk
                return

        orchestrator = ResolutionOrchestrator(db=db)
        async for item in orchestrator.stream_case_resolution(case_id=case.id):
            yield _sse_line(item["event"], item["data"])

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{case_id}/chat/stream")
async def stream_chat_resolution(
    case_id: str,
    buyer: CurrentBuyer,
    db: DbSession,
) -> StreamingResponse:
    case = db.query(Case).filter(Case.id == case_id, Case.buyer_id == buyer.id).first()
    if not case:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Case not found or access denied.",
        )

    async def event_generator() -> AsyncGenerator[str, None]:
        existing_agent = (
            db.query(CaseMessage)
            .filter(CaseMessage.case_id == case.id, CaseMessage.sender_role == "agent")
            .order_by(CaseMessage.created_at.desc())
            .first()
        )
        if case.status not in {"open", "investigating"} and existing_agent is not None:
            badge = existing_agent.decision_badge or _STATUS_TO_BADGE.get(
                case.status, "investigating"
            )
            async for chunk in _stream_text_message(
                case=case,
                full_text=existing_agent.message,
                badge=badge,
                steps=list(existing_agent.tool_calls or []),
                message_id=existing_agent.id,
                source=getattr(existing_agent, "source", "live"),
            ):
                yield chunk
            return

        if case.status in {"open", "investigating"}:
            service = ResolutionService()
            triage = await service.triage_case(db, case.id)
            if not triage.ready:
                investigation = service.investigate(db, case.id)
                question_msg = _save_triage_question(
                    db, case=case, service=service, triage=triage
                )
                steps = list(investigation.steps) + list(question_msg.tool_calls or [])
                async for chunk in _stream_text_message(
                    case=case,
                    full_text=question_msg.message,
                    badge="investigating",
                    steps=steps,
                    message_id=question_msg.id,
                    source=getattr(question_msg, "source", "live"),
                ):
                    yield chunk
                return

        orchestrator = ResolutionOrchestrator(db=db)
        async for item in orchestrator.stream_case_resolution(case_id=case.id):
            yield _sse_line(item["event"], item["data"])

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
