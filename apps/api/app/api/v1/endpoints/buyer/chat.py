import json
from collections.abc import AsyncGenerator
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from app.api.deps import CurrentBuyer, DbSession
from app.core.config import settings
from app.core.limiter import get_user_or_ip, limiter
from app.demo.library import is_scripted_mode
from app.demo.responder import ScriptedResponder
from app.models.case import Case, CaseMessage
from app.models.order import Order
from app.models.seller import Seller
from app.models.shipment import Shipment
from app.schemas.buyer import CaseMessageItem
from app.services.agent.orchestrator import ResolutionOrchestrator
from app.services.audit import AuditLogService
from app.services.llm.client import get_llm_client
from app.services.notifications import notify_escalation_to_seller
from app.services.resolution import ResolutionService

router = APIRouter(prefix="/cases", tags=["Resolution Chat & Streaming"])


class ChatMessageRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000)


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

    # 1. Save customer message turn
    prior_buyer_messages = [
        m.message
        for m in db.query(CaseMessage)
        .filter(CaseMessage.case_id == case.id, CaseMessage.sender_role == "buyer")
        .order_by(CaseMessage.created_at.asc())
        .all()
    ]
    turn_index = db.query(CaseMessage).filter(CaseMessage.case_id == case.id).count()
    cleaned_text = data.message.strip()

    buyer_msg = CaseMessage(
        case_id=case.id,
        sender_role="buyer",
        message=cleaned_text,
    )
    db.add(buyer_msg)
    db.commit()

    # 1b. In Scripted Demo Mode, apply deterministic intent routing while still
    #     preserving real policy evaluation on open/investigating substantive turns.
    if is_scripted_mode():
        order = db.query(Order).filter(Order.id == case.order_id).first()
        seller = db.query(Seller).filter(Seller.id == case.seller_id).first()
        shipment = (
            db.query(Shipment)
            .filter(Shipment.order_id == case.order_id)
            .order_by(Shipment.created_at.desc())
            .first()
        )
        llm_client = get_llm_client()
        responder = llm_client if isinstance(llm_client, ScriptedResponder) else ScriptedResponder()
        if order is not None:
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

            always_conversational = {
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
            should_handle_as_followup = (
                match.intent in always_conversational
                or case.status not in {"investigating", "open"}
            )
            if should_handle_as_followup:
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

                badge_map = {
                    "resolved": "executed",
                    "pending_approval": "needs_approval",
                    "rejected": "not_eligible",
                }
                followup_msg = CaseMessage(
                    case_id=case.id,
                    sender_role="agent",
                    message=reply_text,
                    decision_badge=badge_map.get(case.status, "investigating"),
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

    # 2. If the case is still open/investigating, re-run LLM triage to decide
    #    whether we now have enough info or need another clarifying question.
    if case.status in {"investigating", "open"}:
        service = ResolutionService()
        triage = await service.triage_case(db, case.id)

        if not triage.ready:
            # Still missing info — persist the follow-up question and return it.
            now_iso = datetime.now(UTC).isoformat()
            question_msg = CaseMessage(
                case_id=case.id,
                sender_role="agent",
                message=triage.question,
                tool_calls=[
                    {
                        "tool_name": "triage_complaint",
                        "tool_args": {"category": case.issue_category},
                        "outcome": f"Need more info: {triage.reasoning}",
                        "timestamp": now_iso,
                    }
                ],
                decision_badge="investigating",
                source=service._message_source(),
            )
            db.add(question_msg)
            db.commit()
            db.refresh(question_msg)
            return CaseMessageItem(
                id=question_msg.id,
                sender_role=question_msg.sender_role,
                message=question_msg.message,
                tool_calls=question_msg.tool_calls,
                decision_badge=question_msg.decision_badge,
                source=getattr(question_msg, "source", "live"),
                created_at=question_msg.created_at.isoformat(),
            )

        # Triage says ready — fall through to full policy evaluation below.

    # 3. Run full orchestrator (policy evaluation + Gemini explanation).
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

    orchestrator = ResolutionOrchestrator(db=db)

    async def event_generator() -> AsyncGenerator[str, None]:
        async for item in orchestrator.stream_case_resolution(case_id=case.id):
            event_name = item["event"]
            payload = json.dumps(item["data"])
            yield f"event: {event_name}\ndata: {payload}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
