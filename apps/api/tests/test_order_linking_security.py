"""Regression tests for Section 2: Order linking ownership verification and required seller_id.

Verifies:
- Omitted seller_id is rejected with validation error (422)
- Guessed order number with wrong email fails with generic error
- Order owned by another buyer returns identical generic error
- Matching email on order succeeds
- Same order number across two sellers resolves only to the specified seller
"""

from datetime import UTC, datetime

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.buyer import Buyer
from app.models.order import Order
from app.models.seller import Seller
from app.models.user import User

UNIFORM_ERROR_MESSAGE = (
    "We could not verify this order. Check the order number and the email address on the order."
)


def _setup_seller(db: Session, email: str, store_name: str) -> Seller:
    user = User(
        email=email,
        full_name=store_name,
        password_hash="h",
        role="seller",
        is_active=True,
    )
    db.add(user)
    db.flush()
    seller = Seller(user_id=user.id, store_name=store_name, status="active")
    db.add(seller)
    db.flush()
    return seller


def _setup_order(
    db: Session,
    seller_id: str,
    order_number: str,
    buyer_id: str | None = None,
    customer_email: str | None = None,
) -> Order:
    kwargs = dict(
        seller_id=seller_id,
        order_number=order_number,
        order_date=datetime.now(UTC),
        total_amount=50000,
        currency="INR",
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        shipping_address={"street": "123 Street", "city": "City", "pincode": "560001"},
        items=[{"sku": "SKU-1", "title": "Item 1", "quantity": 1, "unit_price": 500.0, "total_price": 500.0}],
        buyer_id=buyer_id,
    )
    if hasattr(Order, "customer_email"):
        kwargs["customer_email"] = customer_email
    order = Order(**kwargs)
    db.add(order)
    db.flush()
    return order


def test_omitted_seller_id_rejected_with_validation_error(
    client: TestClient, db: Session
) -> None:
    """Omitted seller_id must fail schema validation (422)."""
    res_buyer = client.post(
        "/api/v1/auth/register/buyer",
        json={"email": "buyer_link_val@example.com", "password": "SecurePassword123!", "full_name": "Buyer Val"},
    )
    headers = {"Authorization": f"Bearer {res_buyer.json()['token']}"}

    # Post link request without seller_id
    res = client.post(
        "/api/v1/buyer/orders/link",
        json={"order_number": "ORD-123"},
        headers=headers,
    )
    assert res.status_code == 422, f"Expected 422 for missing seller_id, got {res.status_code}"


def test_order_linking_verifies_customer_email_and_identical_failures(
    client: TestClient, db: Session
) -> None:
    """Linking requires email match; wrong email, already claimed, or missing orders return identical 404."""
    seller = _setup_seller(db, "seller_order_link@example.com", "Order Link Store")

    # Order 1: has customer email of buyer 1
    order_1 = _setup_order(
        db,
        seller_id=seller.id,
        order_number="ORD-OWNER-01",
        customer_email="buyer1_legit@example.com",
    )

    # Order 2: already claimed by another buyer
    buyer_other = client.post(
        "/api/v1/auth/register/buyer",
        json={"email": "buyer_other@example.com", "password": "SecurePassword123!", "full_name": "Other Buyer"},
    )
    other_buyer_record = db.query(Buyer).join(User).filter(User.email == "buyer_other@example.com").first()
    order_2 = _setup_order(
        db,
        seller_id=seller.id,
        order_number="ORD-CLAIMED-02",
        buyer_id=other_buyer_record.id,
        customer_email="buyer_other@example.com",
    )
    db.commit()

    # Register attacker buyer with different email
    res_attacker = client.post(
        "/api/v1/auth/register/buyer",
        json={"email": "attacker@example.com", "password": "SecurePassword123!", "full_name": "Attacker"},
    )
    attacker_headers = {"Authorization": f"Bearer {res_attacker.json()['token']}"}

    # Attacker tries to guess/link order_1 (which belongs to buyer1_legit@example.com)
    res_wrong_email = client.post(
        "/api/v1/buyer/orders/link",
        json={"order_number": "ORD-OWNER-01", "seller_id": seller.id},
        headers=attacker_headers,
    )
    assert res_wrong_email.status_code == 404
    msg_wrong = res_wrong_email.json().get("error", {}).get("message") or res_wrong_email.json().get("detail")
    assert msg_wrong == UNIFORM_ERROR_MESSAGE

    # Attacker tries to link order_2 (already claimed)
    res_claimed = client.post(
        "/api/v1/buyer/orders/link",
        json={"order_number": "ORD-CLAIMED-02", "seller_id": seller.id},
        headers=attacker_headers,
    )
    assert res_claimed.status_code == 404
    msg_claimed = res_claimed.json().get("error", {}).get("message") or res_claimed.json().get("detail")
    assert msg_claimed == UNIFORM_ERROR_MESSAGE

    # Non-existent order
    res_nonexistent = client.post(
        "/api/v1/buyer/orders/link",
        json={"order_number": "ORD-NONEXISTENT", "seller_id": seller.id},
        headers=attacker_headers,
    )
    assert res_nonexistent.status_code == 404
    msg_nonexistent = res_nonexistent.json().get("error", {}).get("message") or res_nonexistent.json().get("detail")
    assert msg_nonexistent == UNIFORM_ERROR_MESSAGE

    # Response messages and statuses must be identical
    assert msg_wrong == msg_claimed == msg_nonexistent == UNIFORM_ERROR_MESSAGE


def test_order_linking_succeeds_with_matching_email(
    client: TestClient, db: Session
) -> None:
    """Buyer with matching email can successfully link unclaimed order."""
    seller = _setup_seller(db, "seller_legit_link@example.com", "Legit Link Store")
    order = _setup_order(
        db,
        seller_id=seller.id,
        order_number="ORD-MATCH-10",
        customer_email="buyer_match@example.com",
    )
    db.commit()

    res_buyer = client.post(
        "/api/v1/auth/register/buyer",
        json={"email": "Buyer_Match@Example.com", "password": "SecurePassword123!", "full_name": "Match Buyer"},
    )
    headers = {"Authorization": f"Bearer {res_buyer.json()['token']}"}

    res = client.post(
        "/api/v1/buyer/orders/link",
        json={"order_number": "ORD-MATCH-10", "seller_id": seller.id},
        headers=headers,
    )
    assert res.status_code == 200
    assert res.json()["order_number"] == "ORD-MATCH-10"

    db.refresh(order)
    assert order.buyer_id is not None


def test_same_order_number_under_two_sellers_resolves_only_to_specified(
    client: TestClient, db: Session
) -> None:
    """When two sellers have the same order number, linking targets strictly the specified seller."""
    seller_1 = _setup_seller(db, "seller_dup_1@example.com", "Seller One")
    seller_2 = _setup_seller(db, "seller_dup_2@example.com", "Seller Two")

    # Both sellers have an order with order_number = "ORD-DUPLICATE-99"
    order_1 = _setup_order(
        db,
        seller_id=seller_1.id,
        order_number="ORD-DUPLICATE-99",
        customer_email="buyer_dup@example.com",
    )
    order_2 = _setup_order(
        db,
        seller_id=seller_2.id,
        order_number="ORD-DUPLICATE-99",
        customer_email="buyer_dup@example.com",
    )
    db.commit()

    res_buyer = client.post(
        "/api/v1/auth/register/buyer",
        json={"email": "buyer_dup@example.com", "password": "SecurePassword123!", "full_name": "Dup Buyer"},
    )
    headers = {"Authorization": f"Bearer {res_buyer.json()['token']}"}

    # Link against seller_2 explicitly
    res = client.post(
        "/api/v1/buyer/orders/link",
        json={"order_number": "ORD-DUPLICATE-99", "seller_id": seller_2.id},
        headers=headers,
    )
    assert res.status_code == 200
    assert res.json()["seller_id"] == seller_2.id

    db.refresh(order_1)
    db.refresh(order_2)
    # seller_1's order must NOT be claimed
    assert order_1.buyer_id is None
    # seller_2's order must be claimed
    assert order_2.buyer_id is not None
