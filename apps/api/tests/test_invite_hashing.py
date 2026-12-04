from __future__ import annotations

import hashlib
from starlette.testclient import TestClient

from app.models.audit import AuditLog
from app.models.seller import Seller, SellerCustomerLink


def _create_seller_and_login(client: TestClient) -> tuple[dict[str, str], str]:
    res = client.post(
        "/api/v1/auth/register/seller",
        json={
            "email": "inv_seller@store.com",
            "password": "Password123!",
            "full_name": "Inv Seller",
            "store_name": "Inv Store",
        },
    )
    assert res.status_code == 201
    token = res.json()["token"]
    csrf = res.json().get("csrf_token") or ""
    headers = {
        "Authorization": f"Bearer {token}",
        "x-csrf-token": csrf,
        "Cookie": f"sr_session={token}; sr_csrf={csrf}",
    }
    seller_id = res.json()["tenant_info"]["seller_id"]
    return headers, seller_id


def _create_buyer_and_login(client: TestClient) -> dict[str, str]:
    res = client.post(
        "/api/v1/auth/register/buyer",
        json={
            "email": "inv_buyer@example.com",
            "password": "Password123!",
            "full_name": "Inv Buyer",
        },
    )
    assert res.status_code == 201
    token = res.json()["token"]
    csrf = res.json().get("csrf_token") or ""
    return {
        "Authorization": f"Bearer {token}",
        "x-csrf-token": csrf,
        "Cookie": f"sr_session={token}; sr_csrf={csrf}",
    }


def test_invite_token_hashed_at_rest(client: TestClient, db) -> None:
    """Test that plaintext invite token is not stored in DB, only its SHA-256 hash."""
    headers, _ = _create_seller_and_login(client)

    create_res = client.post(
        "/api/v1/seller/customers/invites",
        headers=headers,
    )
    assert create_res.status_code == 201
    token = create_res.json()["invite_token"]
    invite_id = create_res.json()["id"]

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()

    # Plaintext query MUST NOT find any column/record with the token
    link_by_hash = db.query(SellerCustomerLink).filter(
        SellerCustomerLink.invite_token_hash == token_hash
    ).first()
    assert link_by_hash is not None
    assert link_by_hash.id == invite_id

    # The model attribute `invite_token` should no longer exist on SellerCustomerLink
    assert not hasattr(SellerCustomerLink, "invite_token") or getattr(link_by_hash, "invite_token", None) is None


def test_get_invites_never_returns_token_or_hash(client: TestClient) -> None:
    """Test that GET /seller/customers/invites never returns the plaintext token or token hash."""
    headers, _ = _create_seller_and_login(client)

    create_res = client.post("/api/v1/seller/customers/invites", headers=headers)
    assert create_res.status_code == 201

    list_res = client.get("/api/v1/seller/customers/invites", headers=headers)
    assert list_res.status_code == 200
    invites = list_res.json()
    assert len(invites) > 0
    for inv in invites:
        assert "invite_token" not in inv or inv["invite_token"] is None
        assert "token" not in inv
        assert "invite_token_hash" not in inv
        assert "token_hash" not in inv


def test_audit_log_invite_created_does_not_contain_token(client: TestClient, db) -> None:
    """Test that audit log for customer.invite_created never records plaintext token or prefix."""
    headers, seller_id = _create_seller_and_login(client)

    create_res = client.post("/api/v1/seller/customers/invites", headers=headers)
    assert create_res.status_code == 201
    token = create_res.json()["invite_token"]

    audit_entry = (
        db.query(AuditLog)
        .filter(AuditLog.seller_id == seller_id, AuditLog.action == "customer.invite_created")
        .order_by(AuditLog.sequence.desc())
        .first()
    )
    assert audit_entry is not None
    payload = audit_entry.payload or {}
    assert "token" not in payload
    assert "invite_token" not in payload
    assert "token_prefix" not in payload
    assert token not in str(payload)


def test_revoke_invite_endpoint_and_idempotence(client: TestClient, db) -> None:
    """Test revoking an invite: marks revoked, makes accept fail, second call is 200."""
    seller_headers, seller_id = _create_seller_and_login(client)
    buyer_headers = _create_buyer_and_login(client)

    create_res = client.post("/api/v1/seller/customers/invites", headers=seller_headers)
    assert create_res.status_code == 201
    token = create_res.json()["invite_token"]
    invite_id = create_res.json()["id"]

    # Revoke the invite
    revoke_res1 = client.post(
        f"/api/v1/seller/customers/invites/{invite_id}/revoke",
        headers=seller_headers,
    )
    assert revoke_res1.status_code == 200
    assert revoke_res1.json().get("status") == "revoked"

    # Database has revoked_at set and status='revoked'
    row = db.query(SellerCustomerLink).filter(SellerCustomerLink.id == invite_id).first()
    assert row.invite_status == "revoked"
    assert row.revoked_at is not None

    # Revoke second time -> idempotent 200
    revoke_res2 = client.post(
        f"/api/v1/seller/customers/invites/{invite_id}/revoke",
        headers=seller_headers,
    )
    assert revoke_res2.status_code == 200

    # Buyer attempting to accept revoked invite must fail
    accept_res = client.post(
        f"/api/v1/buyer/invites/{token}/accept",
        headers=buyer_headers,
    )
    assert accept_res.status_code in (400, 404)

