"""Gate 2 tests: deterministic INR demo dataset, idempotency, safety, and real engine outcomes."""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime

import pytest
from sqlalchemy.orm import Session

from app.core.config import settings
from app.demo.dataset import (
    DEMO_BUYERS,
    DEMO_CASES,
    DEMO_ORDERS,
    DEMO_PENDING_INVITE_TOKEN,
    DEMO_SELLERS,
    reset_demo_dataset,
    seed_demo_dataset,
    verify_demo_dataset,
)
from app.demo.responder import ScriptedResponder
from app.models.buyer import Buyer
from app.models.case import ApprovalRequest, Case, CaseMessage
from app.models.file_upload import FileUpload
from app.models.notification import Notification
from app.models.order import Order
from app.models.seller import Seller, SellerCustomerLink, SellerOperations
from app.models.user import User
from app.services.actions.providers.mock_courier import MockCourierProvider
from app.services.actions.providers.mock_payment import MockPaymentProvider
from app.services.actions.registry import ProviderRegistry
from app.services.actions.service import ActionService
from app.services.approvals import ApprovalService
from app.services.resolution import ResolutionService

EMOJI_REGEX = re.compile(
    "[\U00010000-\U0010ffff"
    "\u2600-\u26ff"
    "\u2700-\u27bf]"
)


def test_demo_seed_refuses_in_prod_and_when_disabled(db: Session) -> None:
    orig_env = settings.ENV
    orig_demo = settings.DEMO_MODE
    try:
        settings.ENV = "production"
        settings.DEMO_MODE = True
        with pytest.raises(RuntimeError, match="production|staging"):
            seed_demo_dataset(db)
        with pytest.raises(RuntimeError, match="production|staging"):
            reset_demo_dataset(db)

        settings.ENV = "staging"
        with pytest.raises(RuntimeError, match="production|staging"):
            seed_demo_dataset(db)

        settings.ENV = "testing"
        settings.DEMO_MODE = False
        with pytest.raises(RuntimeError, match="DEMO_MODE=true"):
            seed_demo_dataset(db)
    finally:
        settings.ENV = orig_env
        settings.DEMO_MODE = orig_demo


def test_demo_seed_idempotent_resettable_and_hygienic(db: Session) -> None:
    now = datetime.now(UTC)
    s1 = seed_demo_dataset(db, reset=True, now=now)
    assert s1.sellers_created == len(DEMO_SELLERS) == 8
    assert s1.buyers_created == len(DEMO_BUYERS) == 13
    assert s1.orders_created == len(DEMO_ORDERS)
    assert s1.cases_created == len(DEMO_CASES)

    # Idempotent re-run adds nothing
    s2 = seed_demo_dataset(db, reset=False, now=now)
    assert s2.sellers_created == 0
    assert s2.buyers_created == 0
    assert s2.orders_created == 0
    assert s2.cases_created == 0

    report = verify_demo_dataset(db)
    assert report["ok"] is True, report
    assert report["non_inr_orders"] == []
    assert report["audit_failures"] == []

    # Reserved domains, no phones, zero emoji, INR only
    users = db.query(User).filter(
        User.email.in_([s.email for s in DEMO_SELLERS] + [b.email for b in DEMO_BUYERS])
    ).all()
    assert len(users) == 21
    for u in users:
        assert u.email.endswith("@example.com") or u.email.endswith("@example.org")
        assert u.phone is None
        assert not EMOJI_REGEX.findall(u.full_name)

    for b in db.query(Buyer).filter(Buyer.user_id.in_([u.id for u in users])).all():
        assert b.phone is None

    for op in db.query(SellerOperations).all():
        assert op.support_phone is None

    for msg in db.query(CaseMessage).all():
        assert not EMOJI_REGEX.findall(msg.message)

    for n in db.query(Notification).filter(Notification.is_demo.is_(True)).all():
        assert not EMOJI_REGEX.findall(n.title + " " + n.body)

    # Pending invite exists and unlinked order ORD-S8-8099 exists
    invite_hash = hashlib.sha256(DEMO_PENDING_INVITE_TOKEN.encode("utf-8")).hexdigest()
    invite_link = (
        db.query(SellerCustomerLink)
        .filter(SellerCustomerLink.invite_token_hash == invite_hash)
        .first()
    )
    assert invite_link is not None
    assert invite_link.invite_status == "pending"
    unlinked = db.query(Order).filter(Order.order_number == "ORD-S8-8099").first()
    assert unlinked is not None and unlinked.buyer_id is None

    # Onboarding seller S5 has status="onboarding" and no policy
    s5_user = db.query(User).filter(User.email == "aarav.cycles@example.com").one()
    s5 = db.query(Seller).filter(Seller.user_id == s5_user.id).one()
    assert s5.status == "onboarding"
    assert len(s5.policies) == 0


@pytest.mark.asyncio
async def test_demo_scenarios_produce_intended_real_engine_outcomes(db: Session) -> None:
    now = datetime.now(UTC)
    seed_demo_dataset(db, reset=True, now=now)

    service = ResolutionService(llm_client=ScriptedResponder())

    def _create_case(
        order_number: str,
        category: str,
        narrative: str,
        *,
        case_suffix: str,
        evidence_ids: list[str] | None = None,
    ) -> Case:
        order = db.query(Order).filter(Order.order_number == order_number).one()
        assert order.buyer_id is not None
        case = Case(
            case_number=f"CASE-TST-{case_suffix}",
            order_id=order.id,
            buyer_id=order.buyer_id,
            seller_id=order.seller_id,
            issue_category=category,
            customer_narrative=narrative,
            evidence_urls=evidence_ids or [],
            status="open",
        )
        db.add(case)
        db.flush()
        return case

    # 1. Auto refund within ceiling (S1/B1 ORD-S1-1001, INR 1,290 <= INR 2,000)
    c1 = _create_case("ORD-S1-1001", "defective", "Seam came undone on sleeve.", case_suffix="01")
    r1 = await service.resolve_case(db, c1.id, now=now)
    assert r1.badge == "executed"
    assert r1.evaluation.reason_code == "REFUND_ELIGIBLE"
    assert r1.evaluation.eligible_amount_minor == 129000

    # 2. Return eligible (S1/B1 ORD-S1-1002)
    c2 = _create_case("ORD-S1-1002", "return", "Color did not suit me.", case_suffix="02")
    r2 = await service.resolve_case(db, c2.id, now=now)
    assert r2.badge == "executed"
    assert r2.evaluation.proposed_action == "return_label"

    # 3. Above ceiling needs approval (S2/B5 ORD-S2-2001, INR 6,490 > INR 3,000)
    c3 = _create_case("ORD-S2-2001", "defective", "Right driver buzzes at mid volume.", case_suffix="03")
    r3 = await service.resolve_case(db, c3.id, now=now)
    assert r3.badge == "needs_approval"
    assert r3.evaluation.reason_code == "APPROVAL_CEILING_EXCEEDED"
    assert r3.approval is not None

    # 4 & 5. Seller approval & rejection on seeded pending ApprovalRequests
    approvals = ApprovalService()
    case_aprv = db.query(Case).filter(Case.case_number == "CASE-DEMO-2002").one()
    req_aprv = db.query(ApprovalRequest).filter(ApprovalRequest.case_id == case_aprv.id).one()
    seller_s2 = db.query(Seller).filter(Seller.id == case_aprv.seller_id).one()
    decided_aprv = approvals.decide(db, approval_id=req_aprv.id, seller=seller_s2, decision="approved", seller_notes="QA confirmed")
    assert decided_aprv.executed is True
    assert case_aprv.status == "resolved"

    case_rej = db.query(Case).filter(Case.case_number == "CASE-DEMO-4004").one()
    req_rej = db.query(ApprovalRequest).filter(ApprovalRequest.case_id == case_rej.id).one()
    seller_s4 = db.query(Seller).filter(Seller.id == case_rej.seller_id).one()
    decided_rej = approvals.decide(db, approval_id=req_rej.id, seller=seller_s4, decision="rejected", seller_notes="Custom planter clearance")
    assert decided_rej.executed is False
    assert case_rej.status == "rejected"

    # 6. Return window expired (S7/B10 ORD-S7-7001, 18d > 7d)
    c6 = _create_case("ORD-S7-7001", "return", "Unused bedsheet return.", case_suffix="06")
    r6 = await service.resolve_case(db, c6.id, now=now)
    assert r6.badge == "not_eligible"
    assert r6.evaluation.reason_code == "RETURN_WINDOW_EXPIRED"

    # 7. Non-returnable item (S3/B2 ORD-S3-3004, perishables)
    c7 = _create_case("ORD-S3-3004", "return", "Did not like oil aroma.", case_suffix="07")
    r7 = await service.resolve_case(db, c7.id, now=now)
    assert r7.badge == "not_eligible"
    assert r7.evaluation.reason_code == "NON_RETURNABLE_ITEM"

    # 8. Damage needs photo (S3/B7 ORD-S3-3002, pantry_jars, 0 photos)
    c8 = _create_case("ORD-S3-3002", "damaged", "Jar lid cracked on delivery.", case_suffix="08")
    triage8 = await service.triage_case(db, c8.id)
    assert triage8.ready is False
    r8 = await service.resolve_case(db, c8.id, now=now)
    assert r8.badge == "not_eligible"
    assert r8.evaluation.reason_code == "MISSING_DAMAGE_PHOTO"

    # 9. Damage with photo (S3/B7 ORD-S3-3003 + uploaded photo -> executed!)
    ev_file = db.query(FileUpload).filter(FileUpload.stored_filename == "demo-evidence-crock-3003.png").one()
    c9 = _create_case(
        "ORD-S3-3003",
        "damaged",
        "Ceramic crock chipped at rim; photo attached.",
        case_suffix="09",
        evidence_ids=[ev_file.id],
    )
    triage9 = await service.triage_case(db, c9.id)
    assert triage9.ready is True
    r9 = await service.resolve_case(db, c9.id, now=now)
    assert r9.badge == "executed"
    assert r9.evaluation.reason_code == "REFUND_ELIGIBLE"

    # 10. Pre-shipment cancellation (S1/B2 ORD-S1-1003, placed)
    c10 = _create_case("ORD-S1-1003", "cancellation", "Cancel before dispatch please.", case_suffix="10")
    r10 = await service.resolve_case(db, c10.id, now=now)
    assert r10.badge == "executed"

    # 11. Post-shipment cancellation (S2/B10 ORD-S2-2003, shipped)
    c11 = _create_case("ORD-S2-2003", "cancellation", "Cancel shipped mic order.", case_suffix="11")
    r11 = await service.resolve_case(db, c11.id, now=now)
    assert r11.badge == "not_eligible"
    assert r11.evaluation.reason_code == "CANCELLATION_WINDOW_CLOSED"

    # 12. Delay proactive credit (S4/B1 ORD-S4-4002, 4d late -> INR 450 capped)
    c12 = _create_case("ORD-S4-4002", "delay", "Parcel delayed beyond promised date.", case_suffix="12")
    r12 = await service.resolve_case(db, c12.id, now=now)
    assert r12.badge == "executed"
    assert r12.evaluation.reason_code == "DELAY_COMPENSATION_ELIGIBLE"
    assert r12.evaluation.eligible_amount_minor == 45000

    # 13. Delay threshold not met (S4/B4 ORD-S4-4003, 1d late < 2d)
    c13 = _create_case("ORD-S4-4003", "delay", "Bhai order 1 day late hai.", case_suffix="13")
    r13 = await service.resolve_case(db, c13.id, now=now)
    assert r13.badge == "not_eligible"
    assert r13.evaluation.reason_code == "DELAY_THRESHOLD_NOT_MET"

    # 14. COD store credit (S6/B4 ORD-S6-6002, cod paid -> wallet_credit)
    c14 = _create_case("ORD-S6-6002", "defective", "Purifier fan rattles loudly.", case_suffix="14")
    r14 = await service.resolve_case(db, c14.id, now=now)
    assert r14.badge == "executed"
    assert r14.evaluation.proposed_action == "wallet_credit"

    # 15. Non-serviceable PIN (S4/B6 ORD-S4-4001, INR 2,490 > 2,000 + PIN 190001)
    c15 = _create_case("ORD-S4-4001", "return", "Lamp shade is uneven.", case_suffix="15")
    r15 = await service.resolve_case(db, c15.id, now=now)
    assert r15.badge == "needs_approval"

    # 16. Fraud threshold exceeded (S2/B12 ORD-S2-2012, 4 prior refunds in 30d > 3)
    c16 = _create_case("ORD-S2-2012", "defective", "Left earcup stops intermittently.", case_suffix="16")
    r16 = await service.resolve_case(db, c16.id, now=now)
    assert r16.badge == "needs_approval"
    assert r16.evaluation.reason_code == "FRAUD_LIMIT_EXCEEDED_ESCALATED"

    # 17. Duplicate claim (S2/B8 ORD-S2-2008, existing active CASE-DEMO-2008)
    c17 = _create_case("ORD-S2-2008", "defective", "Submitting defective claim again.", case_suffix="17")
    r17 = await service.resolve_case(db, c17.id, now=now)
    assert r17.badge == "not_eligible"
    assert r17.evaluation.reason_code == "DUPLICATE_CLAIM"

    # 18. Conflicting data high-value (S6/B13 ORD-S6-6001, INR 24,990 > 5,000)
    c18 = _create_case("ORD-S6-6001", "missing_item", "Dosing cup and tamper missing in box.", case_suffix="18")
    r18 = await service.resolve_case(db, c18.id, now=now)
    assert r18.badge == "needs_approval"
    assert r18.evaluation.reason_code == "APPROVAL_CEILING_EXCEEDED"

    # 19. Connector failure leaves financial action unexecuted and safe to retry
    failing_payment = MockPaymentProvider()
    failing_payment.configure_outcome("refund", "timeout")
    fail_service = ResolutionService(
        llm_client=ScriptedResponder(),
        action_service=ActionService(
            registry=ProviderRegistry(
                payment_provider=failing_payment,
                courier_provider=MockCourierProvider(),
            )
        ),
    )
    c19 = _create_case("ORD-S1-1002", "defective", "Thread pull on stole weave.", case_suffix="19")
    r19 = await fail_service.resolve_case(db, c19.id, now=now)
    assert r19.action_run is not None
    assert r19.action_run.executed is False
    assert r19.badge == "needs_approval"
