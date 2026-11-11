from datetime import UTC, datetime, timedelta
import hashlib

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.buyer import Buyer
from app.models.order import Order
from app.models.seller import Seller, SellerCustomerLink, SellerPolicy
from app.models.user import User


def test_public_sellers_directory_listing(client: TestClient, db: Session):
    # Setup test active seller
    seller_user = User(
        email="directory_seller@example.com",
        full_name="Directory Seller",
        password_hash="hash123",
        role="seller",
        is_active=True,
    )
    db.add(seller_user)
    db.flush()

    seller = Seller(
        user_id=seller_user.id,
        store_name="Lumina Lifestyle",
        status="active",
        onboarding_step=4,
    )
    db.add(seller)
    db.flush()

    policy = SellerPolicy(
        seller_id=seller.id,
        version=1,
        is_active=True,
        policy_yaml="returns:\n  window_days: 14\nrefunds:\n  auto_approve_max_amount: 3000\n",
        parsed_rules={
            "returns": {
                "window_days": 14,
                "return_shipping_paid_by": "seller",
                "eligible_categories": ["apparel", "home"],
            },
            "refunds": {"auto_approve_max_amount": 3000},
        },
    )
    db.add(policy)
    db.commit()

    # Public directory query
    res = client.get("/api/v1/sellers/directory")
    assert res.status_code == 200
    data = res.json()
    assert isinstance(data, list)
    matching = [s for s in data if s["store_name"] == "Lumina Lifestyle"]
    assert len(matching) == 1
    assert matching[0]["return_window_days"] == 14
    assert matching[0]["auto_approve_max_amount"] == 3000.0

    # Test search query filter
    search_res = client.get("/api/v1/sellers/directory?q=Lumina")
    assert search_res.status_code == 200
    search_data = search_res.json()
    assert len(search_data) >= 1
    assert any(s["store_name"] == "Lumina Lifestyle" for s in search_data)


def test_invite_token_validation_and_expiration(client: TestClient, db: Session):
    seller_user = User(
        email="inv_seller@example.com",
        full_name="Invite Seller",
        password_hash="h",
        role="seller",
        is_active=True,
    )
    db.add(seller_user)
    db.flush()
    seller = Seller(user_id=seller_user.id, store_name="Invite Test Store", status="active")
    db.add(seller)
    db.flush()

    # Active valid invite
    active_token = "valid-test-token-12345"
    link_valid = SellerCustomerLink(
        seller_id=seller.id,
        invite_token_hash=hashlib.sha256(active_token.encode("utf-8")).hexdigest(),
        invite_status="pending",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db.add(link_valid)

    # Expired invite
    expired_token = "expired-token-99999"
    link_expired = SellerCustomerLink(
        seller_id=seller.id,
        invite_token_hash=hashlib.sha256(expired_token.encode("utf-8")).hexdigest(),
        invite_status="pending",
        expires_at=datetime.now(UTC) - timedelta(days=1),
    )
    db.add(link_expired)
    db.commit()

    # Check valid token
    res = client.get(f"/api/v1/invites/{active_token}")
    assert res.status_code == 200
    data = res.json()
    assert data["valid"] is True
    assert data["seller_name"] == "Invite Test Store"

    # Check expired token
    res_exp = client.get(f"/api/v1/invites/{expired_token}")
    assert res_exp.status_code == 200
    assert res_exp.json()["valid"] is False
    assert "expired" in res_exp.json()["message"].lower()

    # Check non-existent token
    res_none = client.get("/api/v1/invites/nonexistent-token-abc")
    assert res_none.status_code == 404


def test_buyer_accepts_invite_and_links_orders(client: TestClient, db: Session):
    # Setup seller and order
    seller_user = User(
        email="s_link@example.com",
        full_name="Link Seller",
        password_hash="h",
        role="seller",
        is_active=True,
    )
    db.add(seller_user)
    db.flush()
    seller = Seller(user_id=seller_user.id, store_name="Link Demo Store", status="active")
    db.add(seller)
    db.flush()

    test_order = Order(
        seller_id=seller.id,
        order_number="ORD-LINK-01",
        order_date=datetime.now(UTC),
        total_amount=150000,
        currency="INR",
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        shipping_address={"street": "123 MG Road", "city": "Bengaluru", "pincode": "560001"},
        items=[
            {
                "sku": "SKU-1",
                "title": "Test Item",
                "quantity": 1,
                "unit_price": 1500.0,
                "total_price": 1500.0,
            }
        ],
    )
    db.add(test_order)

    # Register buyer
    res_buyer = client.post(
        "/api/v1/auth/register/buyer",
        json={
            "email": "buyer_claim@example.com",
            "password": "SecurePassword123!",
            "full_name": "Aarav Sharma",
        },
    )
    assert res_buyer.status_code == 201
    buyer_token = res_buyer.json()["token"]
    buyer_headers = {"Authorization": f"Bearer {buyer_token}"}

    # Create invite
    token = "token-for-aarav-123"
    link = SellerCustomerLink(
        seller_id=seller.id,
        invite_token_hash=hashlib.sha256(token.encode("utf-8")).hexdigest(),
        invite_status="pending",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db.add(link)
    db.commit()

    # Buyer accepts invite
    res_accept = client.post(f"/api/v1/invites/{token}/accept", headers=buyer_headers)
    assert res_accept.status_code == 200
    assert res_accept.json()["success"] is True

    # Invite connects buyer to seller, but does NOT automatically claim unowned orders
    res_orders = client.get("/api/v1/buyer/orders", headers=buyer_headers)
    assert res_orders.status_code == 200
    orders_data = res_orders.json()
    assert len(orders_data) == 0


def test_complaint_case_creation_and_scoping(client: TestClient, db: Session):
    # Create buyer A
    res_a = client.post(
        "/api/v1/auth/register/buyer",
        json={
            "email": "buyer_a@example.com",
            "password": "SecurePassword123!",
            "full_name": "Buyer A",
        },
    )
    token_a = res_a.json()["token"]
    headers_a = {"Authorization": f"Bearer {token_a}"}

    # Create buyer B
    res_b = client.post(
        "/api/v1/auth/register/buyer",
        json={
            "email": "buyer_b@example.com",
            "password": "SecurePassword123!",
            "full_name": "Buyer B",
        },
    )
    token_b = res_b.json()["token"]
    headers_b = {"Authorization": f"Bearer {token_b}"}

    # Get Buyer A DB object
    buyer_a_user = db.query(User).filter(User.email == "buyer_a@example.com").first()
    buyer_a = db.query(Buyer).filter(Buyer.user_id == buyer_a_user.id).first()

    # Seller & Order for Buyer A
    seller_user = User(
        email="s_case@example.com",
        full_name="Case Seller User",
        password_hash="h",
        role="seller",
        is_active=True,
    )
    db.add(seller_user)
    db.flush()
    seller = Seller(user_id=seller_user.id, store_name="Case Seller", status="active")
    db.add(seller)
    db.flush()

    order_a = Order(
        seller_id=seller.id,
        buyer_id=buyer_a.id,
        order_number="ORD-CASE-A",
        order_date=datetime.now(UTC),
        total_amount=249900,
        currency="INR",
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        shipping_address={"street": "A Street", "city": "Bengaluru", "pincode": "560001"},
        items=[
            {
                "sku": "TSHIRT",
                "title": "Premium Shirt",
                "quantity": 1,
                "unit_price": 2499.0,
                "total_price": 2499.0,
            }
        ],
    )
    db.add(order_a)
    db.commit()

    # Buyer B attempts to raise case on Buyer A's order -> Should be FORBIDDEN
    res_steal = client.post(
        "/api/v1/buyer/cases",
        headers=headers_b,
        json={
            "order_id": order_a.id,
            "issue_category": "damaged",
            "customer_narrative": "I received broken package.",
        },
    )
    assert res_steal.status_code == 403

    # Buyer A creates complaint case on their order
    res_case = client.post(
        "/api/v1/buyer/cases",
        headers=headers_a,
        json={
            "order_id": order_a.id,
            "issue_category": "damaged",
            "customer_narrative": "Shirt arrived torn at the left seam with damaged packaging.",
            "evidence_urls": ["upload-uuid-1", "upload-uuid-2"],
        },
    )
    assert res_case.status_code == 200
    case_data = res_case.json()
    case_id = case_data["id"]
    assert case_data["order_number"] == "ORD-CASE-A"
    # Case Seller has no active policy, so immediate evaluation marks it not_eligible/rejected
    assert case_data["status"] == "rejected"
    assert case_data["decision"] == "not_eligible"

    # Buyer A views their cases list
    res_list = client.get("/api/v1/buyer/cases", headers=headers_a)
    assert res_list.status_code == 200
    assert len(res_list.json()) >= 1

    # Buyer A views case detail
    res_detail = client.get(f"/api/v1/buyer/cases/{case_id}", headers=headers_a)
    assert res_detail.status_code == 200
    detail_data = res_detail.json()
    assert detail_data["case"]["id"] == case_id
    assert (
        detail_data["customer_narrative"]
        == "Shirt arrived torn at the left seam with damaged packaging."
    )
    assert len(detail_data["messages"]) >= 2  # Buyer narrative + Agent greeting

    # Buyer B attempts to view Buyer A's case detail -> 404 Not Found (scoped)
    res_b_view = client.get(f"/api/v1/buyer/cases/{case_id}", headers=headers_b)
    assert res_b_view.status_code == 404


def test_buyer_complaint_submission_with_uploaded_photo_and_null_evidence_sanitization(
    client: TestClient,
    db: Session,
) -> None:
    import io
    from datetime import UTC, datetime

    from app.core.security import hash_password
    from app.models.buyer import Buyer
    from app.models.order import Order
    from app.models.seller import Seller
    from app.models.user import User

    seller_user = User(
        email="seller_upload_case@test.com",
        password_hash=hash_password("SellerPass123!"),
        role="seller",
        full_name="Evidence Shop Owner",
    )
    db.add(seller_user)
    db.flush()
    seller = Seller(user_id=seller_user.id, store_name="Evidence Shop")
    db.add(seller)
    db.flush()

    buyer_user = User(
        email="buyer_upload_case@test.com",
        password_hash=hash_password("BuyerPass123!"),
        role="buyer",
        full_name="Photo Buyer",
    )
    db.add(buyer_user)
    db.flush()
    buyer = Buyer(user_id=buyer_user.id)
    db.add(buyer)
    db.flush()

    order1 = Order(
        seller_id=seller.id,
        buyer_id=buyer.id,
        order_number="ORD-PHOTO-1",
        order_date=datetime.now(UTC),
        order_status="delivered",
        total_amount=99900,
        currency="INR",
        payment_method="prepaid",
        payment_status="captured",
        shipping_address={"street": "1 Main", "city": "Bengaluru", "pincode": "560001"},
        items=[],
    )
    order2 = Order(
        seller_id=seller.id,
        buyer_id=buyer.id,
        order_number="ORD-PHOTO-2",
        order_date=datetime.now(UTC),
        order_status="delivered",
        total_amount=49900,
        currency="INR",
        payment_method="prepaid",
        payment_status="captured",
        shipping_address={"street": "1 Main", "city": "Bengaluru", "pincode": "560001"},
        items=[],
    )
    db.add_all([order1, order2])
    db.commit()

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "buyer_upload_case@test.com", "password": "BuyerPass123!"},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

    jpeg_bytes = b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00`\x00`\x00\x00\xff\xdb"
    upload_res = client.post(
        "/api/v1/files/upload",
        headers=headers,
        files={"file": ("hack 1.jpg", io.BytesIO(jpeg_bytes), "image/jpeg")},
    )
    assert upload_res.status_code == 201
    upload_data = upload_res.json()
    assert upload_data["file_id"] == upload_data["id"]

    # Case creation with uploaded file ID succeeds and attaches the file
    res_case = client.post(
        "/api/v1/buyer/cases",
        headers=headers,
        json={
            "order_id": order1.id,
            "issue_category": "missing_item",
            "customer_narrative": "the item is broken into pieces",
            "evidence_urls": [upload_data["file_id"]],
        },
    )
    assert res_case.status_code == 200
    case_id = res_case.json()["id"]
    detail_res = client.get(f"/api/v1/buyer/cases/{case_id}", headers=headers)
    assert detail_res.status_code == 200
    assert detail_res.json()["evidence_urls"] == [upload_data["file_id"]]

    # Stale client null/empty entries in evidence_urls do not cause 422
    res_null_case = client.post(
        "/api/v1/buyer/cases",
        headers=headers,
        json={
            "order_id": order2.id,
            "issue_category": "damaged",
            "customer_narrative": "the package arrived broken into pieces",
            "evidence_urls": [None, ""],
        },
    )
    assert res_null_case.status_code == 200


def test_complaint_submission_triggers_immediate_policy_and_agent_response(
    client: TestClient,
    db: Session,
) -> None:
    """Submitting a complaint immediately evaluates merchant policy and persists an agent response."""
    from app.core.security import hash_password
    from app.models.shipment import Shipment
    from app.schemas.policy import parse_and_validate_yaml, policy_rules_dict

    now = datetime.now(UTC)

    seller_user = User(
        email="s_autoresolve@test.com",
        password_hash=hash_password("SellerPass123!"),
        role="seller",
        full_name="Auto Resolve Merchant",
        is_active=True,
    )
    buyer_user = User(
        email="b_autoresolve@test.com",
        password_hash=hash_password("BuyerPass123!"),
        role="buyer",
        full_name="Auto Resolve Buyer",
        is_active=True,
    )
    db.add_all([seller_user, buyer_user])
    db.flush()

    seller = Seller(
        user_id=seller_user.id,
        store_name="Auto Resolve Shop",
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
        order_number="ORD-AUTO-01",
        customer_email=buyer_user.email,
        order_date=now - timedelta(days=2),
        total_amount=40000,  # INR 400.00 <= 500 auto-approve ceiling
        currency="INR",
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        shipping_address={"street": "1 Main", "city": "Mumbai", "pincode": "400001"},
        items=[{"sku": "SKU-1", "title": "Phone Case", "quantity": 1, "unit_price": 400.0}],
    )
    db.add(order)
    db.flush()

    db.add(
        Shipment(
            order_id=order.id,
            courier_partner="Delhivery",
            tracking_number="TRK-AUTO-01",
            dispatch_pincode="560001",
            destination_pincode="400001",
            actual_delivery_date=now - timedelta(days=1),
            status="delivered",
        )
    )
    db.commit()

    login_res = client.post(
        "/api/v1/auth/login",
        json={"email": "b_autoresolve@test.com", "password": "BuyerPass123!"},
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.json()['token']}"}

    res_case = client.post(
        "/api/v1/buyer/cases",
        headers=headers,
        json={
            "order_id": order.id,
            "issue_category": "return",
            "customer_narrative": "Unopened item, would like to return within policy window.",
        },
    )
    assert res_case.status_code == 200
    case_data = res_case.json()
    assert case_data["status"] == "resolved"
    assert case_data["decision"] == "executed"

    detail_res = client.get(f"/api/v1/buyer/cases/{case_data['id']}", headers=headers)
    assert detail_res.status_code == 200
    messages = detail_res.json()["messages"]
    assert len(messages) == 2
    assert messages[0]["sender_role"] == "buyer"
    assert messages[1]["sender_role"] == "agent"
    assert messages[1]["decision_badge"] == "executed"
    assert len(messages[1]["tool_calls"]) == 4
