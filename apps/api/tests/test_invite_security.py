"""Regression tests for Section 1: Invite acceptance isolation and atomicity.

Verifies that accepting an invite NEVER assigns unowned orders to the accepting buyer,
that acceptance is single-use and atomic, idempotent for the same buyer,
and rejects expired, revoked, or already-claimed invites.
"""

from datetime import UTC, datetime, timedelta
import hashlib

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.buyer import Buyer
from app.models.order import Order
from app.models.seller import Seller, SellerCustomerLink
from app.models.user import User


def test_invite_acceptance_never_hands_over_unowned_orders(
    client: TestClient, db: Session
) -> None:
    """Accepting an invite links only the buyer to the seller and leaves orders unassigned."""
    seller_user = User(
        email="seller_inv_orders@example.com",
        full_name="Seller Inv Orders",
        password_hash="h",
        role="seller",
        is_active=True,
    )
    db.add(seller_user)
    db.flush()
    seller = Seller(user_id=seller_user.id, store_name="Inv Orders Store", status="active")
    db.add(seller)
    db.flush()

    # Seller has 3 orders with buyer_id = NULL belonging to other people
    orders = []
    for i in range(1, 4):
        order = Order(
            seller_id=seller.id,
            order_number=f"ORD-UNOWNED-0{i}",
            order_date=datetime.now(UTC),
            total_amount=10000 * i,
            currency="INR",
            payment_method="prepaid",
            payment_status="captured",
            order_status="delivered",
            shipping_address={"street": "123 Street", "city": "City", "pincode": "560001"},
            items=[{"sku": f"SKU-{i}", "title": f"Item {i}", "quantity": 1, "unit_price": 100.0, "total_price": 100.0}],
            buyer_id=None,
        )
        db.add(order)
        orders.append(order)
    db.flush()

    # Register buyer A
    res_buyer_a = client.post(
        "/api/v1/auth/register/buyer",
        json={
            "email": "buyer_a_isolation@example.com",
            "password": "SecurePassword123!",
            "full_name": "Buyer A Isolation",
        },
    )
    assert res_buyer_a.status_code == 201
    buyer_a_token = res_buyer_a.json()["token"]
    buyer_a_headers = {"Authorization": f"Bearer {buyer_a_token}"}

    # Create invite token
    invite_token = "inv-isolation-test-token-123"
    link = SellerCustomerLink(
        seller_id=seller.id,
        invite_token_hash=hashlib.sha256(invite_token.encode("utf-8")).hexdigest(),
        invite_status="pending",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db.add(link)
    db.commit()

    # Buyer A accepts invite
    res_accept = client.post(f"/api/v1/invites/{invite_token}/accept", headers=buyer_a_headers)
    assert res_accept.status_code == 200

    # Assert all 3 orders still have buyer_id = None
    for o in orders:
        db.refresh(o)
        assert o.buyer_id is None, f"Order {o.order_number} was hijacked by invite acceptance!"

    # Assert Buyer A's order list is completely empty
    res_orders = client.get("/api/v1/buyer/orders", headers=buyer_a_headers)
    assert res_orders.status_code == 200
    assert len(res_orders.json()) == 0


def test_invite_acceptance_single_use_and_reaccept_idempotence(
    client: TestClient, db: Session
) -> None:
    """Invite is single-use; repeat accept by same buyer is idempotent; second buyer is rejected."""
    seller_user = User(
        email="seller_atom@example.com",
        full_name="Seller Atom",
        password_hash="h",
        role="seller",
        is_active=True,
    )
    db.add(seller_user)
    db.flush()
    seller = Seller(user_id=seller_user.id, store_name="Atom Store", status="active")
    db.add(seller)
    db.flush()

    res_buyer_1 = client.post(
        "/api/v1/auth/register/buyer",
        json={
            "email": "buyer_atom_1@example.com",
            "password": "SecurePassword123!",
            "full_name": "Buyer Atom 1",
        },
    )
    token_b1 = res_buyer_1.json()["token"]
    headers_b1 = {"Authorization": f"Bearer {token_b1}"}

    res_buyer_2 = client.post(
        "/api/v1/auth/register/buyer",
        json={
            "email": "buyer_atom_2@example.com",
            "password": "SecurePassword123!",
            "full_name": "Buyer Atom 2",
        },
    )
    token_b2 = res_buyer_2.json()["token"]
    headers_b2 = {"Authorization": f"Bearer {token_b2}"}

    invite_token = "inv-atom-test-token-456"
    link = SellerCustomerLink(
        seller_id=seller.id,
        invite_token_hash=hashlib.sha256(invite_token.encode("utf-8")).hexdigest(),
        invite_status="pending",
        expires_at=datetime.now(UTC) + timedelta(days=7),
    )
    db.add(link)
    db.commit()

    # Buyer 1 accepts invite successfully
    res1 = client.post(f"/api/v1/invites/{invite_token}/accept", headers=headers_b1)
    assert res1.status_code == 200
    assert res1.json()["success"] is True

    # Re-accept by Buyer 1 is a no-op success (idempotent)
    res1_repeat = client.post(f"/api/v1/invites/{invite_token}/accept", headers=headers_b1)
    assert res1_repeat.status_code == 200
    assert res1_repeat.json()["success"] is True

    # Buyer 2 tries to accept the already-claimed invite -> fails with generic invalid invite response
    res2 = client.post(f"/api/v1/invites/{invite_token}/accept", headers=headers_b2)
    assert res2.status_code in (400, 404)
    # The message should not leak that another account claimed it
    assert "another account" not in res2.json().get("detail", "").lower()


def test_invite_acceptance_expired_and_revoked(
    client: TestClient, db: Session
) -> None:
    """Expired or revoked invites cannot be accepted."""
    seller_user = User(
        email="seller_exp@example.com",
        full_name="Seller Exp",
        password_hash="h",
        role="seller",
        is_active=True,
    )
    db.add(seller_user)
    db.flush()
    seller = Seller(user_id=seller_user.id, store_name="Exp Store", status="active")
    db.add(seller)
    db.flush()

    res_buyer = client.post(
        "/api/v1/auth/register/buyer",
        json={
            "email": "buyer_exp@example.com",
            "password": "SecurePassword123!",
            "full_name": "Buyer Exp",
        },
    )
    headers_buyer = {"Authorization": f"Bearer {res_buyer.json()['token']}"}

    # Expired invite
    link_exp = SellerCustomerLink(
        seller_id=seller.id,
        invite_token_hash=hashlib.sha256(b"inv-expired-999").hexdigest(),
        invite_status="pending",
        expires_at=datetime.now(UTC) - timedelta(hours=1),
    )
    db.add(link_exp)

    # Revoked invite
    link_rev = SellerCustomerLink(
        seller_id=seller.id,
        invite_token_hash=hashlib.sha256(b"inv-revoked-999").hexdigest(),
        invite_status="revoked",
        expires_at=datetime.now(UTC) + timedelta(days=7),
        revoked_at=datetime.now(UTC),
    )
    db.add(link_rev)
    db.commit()

    res_exp = client.post("/api/v1/invites/inv-expired-999/accept", headers=headers_buyer)
    assert res_exp.status_code in (400, 404)

    res_rev = client.post("/api/v1/invites/inv-revoked-999/accept", headers=headers_buyer)
    assert res_rev.status_code in (400, 404)
