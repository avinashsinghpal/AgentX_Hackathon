from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.buyer import Buyer
from app.models.order import Order
from app.models.seller import Seller, SellerPolicy
from app.models.shipment import Shipment
from app.models.user import User
from app.schemas.policy import parse_and_validate_yaml, policy_rules_dict


def _seed_seller_buyer_order(
    db: Session,
    *,
    suffix: str,
    amount_minor: int = 40000,
) -> tuple[Order, str]:
    now = datetime.now(UTC)
    seller_user = User(
        email=f"s_triage_{suffix}@test.com",
        password_hash=hash_password("SellerPass123!"),
        role="seller",
        full_name="Triage Merchant",
        is_active=True,
    )
    buyer_user = User(
        email=f"b_triage_{suffix}@test.com",
        password_hash=hash_password("BuyerPass123!"),
        role="buyer",
        full_name="Triage Buyer",
        is_active=True,
    )
    db.add_all([seller_user, buyer_user])
    db.flush()

    seller = Seller(
        user_id=seller_user.id,
        store_name=f"Triage Shop {suffix}",
        currency="INR",
        status="active",
        onboarding_step=4,
    )
    buyer = Buyer(user_id=buyer_user.id)
    db.add_all([seller, buyer])
    db.flush()

    policy_yaml = """
version: 1
currency: INR
returns:
  window_days: 7
refunds:
  auto_approve_up_to: 500
damage_claims:
  require_photo: true
  report_within_days: 2
"""
    ok, parsed, _ = parse_and_validate_yaml(policy_yaml)
    assert ok and parsed is not None
    db.add(
        SellerPolicy(
            seller_id=seller.id,
            version=1,
            is_active=True,
            policy_yaml=policy_yaml,
            parsed_rules=policy_rules_dict(parsed),
            currency="INR",
        )
    )

    order = Order(
        seller_id=seller.id,
        buyer_id=buyer.id,
        order_number=f"ORD-TRIAGE-{suffix}",
        customer_email=buyer_user.email,
        order_date=now - timedelta(days=2),
        total_amount=amount_minor,
        currency="INR",
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        shipping_address={"street": "1 Main", "city": "Mumbai", "pincode": "400001"},
        items=[{"sku": "SKU-1", "title": "Widget", "quantity": 1, "unit_price": amount_minor / 100.0}],
    )
    db.add(order)
    db.flush()

    db.add(
        Shipment(
            order_id=order.id,
            courier_partner="Delhivery",
            tracking_number=f"TRK-TRIAGE-{suffix}",
            dispatch_pincode="560001",
            destination_pincode="400001",
            actual_delivery_date=now - timedelta(days=1),
            status="delivered",
        )
    )
    db.commit()
    return order, buyer_user.email


def test_damaged_complaint_without_photo_asks_question_then_evaluates_on_reply(
    client: TestClient,
    db: Session,
) -> None:
    """Ambiguous/incomplete complaint enters chat triage instead of immediately rejecting."""
    order, buyer_email = _seed_seller_buyer_order(db, suffix="dmg01")

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": buyer_email, "password": "BuyerPass123!"},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

    # 1. Submit damaged complaint without evidence
    create_res = client.post(
        "/api/v1/buyer/cases",
        headers=headers,
        json={
            "order_id": order.id,
            "issue_category": "damaged",
            "customer_narrative": "Box arrived torn and item inside is cracked.",
            "evidence_urls": [],
        },
    )
    assert create_res.status_code == 200
    case_data = create_res.json()
    assert case_data["status"] == "investigating"
    assert case_data["decision"] is None

    # Agent should have posted a clarifying question
    detail_res = client.get(f"/api/v1/buyer/cases/{case_data['id']}", headers=headers)
    assert detail_res.status_code == 200
    messages = detail_res.json()["messages"]
    assert len(messages) == 2
    assert messages[1]["sender_role"] == "agent"
    assert messages[1]["decision_badge"] == "investigating"
    assert "photo" in messages[1]["message"].lower()

    # 2. Buyer replies in chat; triage re-evaluates and runs deterministic policy engine
    chat_res = client.post(
        f"/api/v1/buyer/cases/{case_data['id']}/chat",
        headers=headers,
        json={"message": "I do not have a photo handy right now, please evaluate."},
    )
    assert chat_res.status_code == 200
    reply_data = chat_res.json()
    assert reply_data["sender_role"] == "agent"
    assert reply_data["decision_badge"] == "not_eligible"

    after_res = client.get(f"/api/v1/buyer/cases/{case_data['id']}", headers=headers)
    assert after_res.status_code == 200
    assert after_res.json()["case"]["status"] == "rejected"
    assert after_res.json()["case"]["decision"] == "not_eligible"


def test_clear_return_complaint_above_ceiling_escalates_for_approval_on_submit(
    client: TestClient,
    db: Session,
) -> None:
    """Clear complaint needing seller approval goes straight to pending_approval on submit."""
    order, buyer_email = _seed_seller_buyer_order(db, suffix="ret01", amount_minor=150000)

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": buyer_email, "password": "BuyerPass123!"},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

    create_res = client.post(
        "/api/v1/buyer/cases",
        headers=headers,
        json={
            "order_id": order.id,
            "issue_category": "return",
            "customer_narrative": "Ordered wrong size, unopened, requesting standard return.",
        },
    )
    assert create_res.status_code == 200
    case_data = create_res.json()
    assert case_data["status"] == "pending_approval"
    assert case_data["decision"] == "needs_approval"

