"""Tests for Phase 4: Demo pacing, SSE streaming, guarded demo auth, notifications, and summaries."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import settings
from app.demo import pacing
from app.demo.dataset import seed_demo_dataset
from app.models.audit import AuditLog
from app.models.buyer import Buyer
from app.models.notification import Notification
from app.models.order import Order
from app.models.seller import Seller
from app.models.user import User


def _parse_sse(raw_body: str) -> list[tuple[str, dict]]:
    events: list[tuple[str, dict]] = []
    current_event = "message"
    for block in raw_body.strip().split("\n\n"):
        if not block.strip():
            continue
        data_lines: list[str] = []
        ev = current_event
        for line in block.splitlines():
            if line.startswith("event:"):
                ev = line.removeprefix("event:").strip()
            elif line.startswith("data:"):
                data_lines.append(line.removeprefix("data:").strip())
        if data_lines:
            events.append((ev, json.loads("\n".join(data_lines))))
    return events


def test_pacing_scale_zero_and_default_bounds(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ENV", "testing")
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "scripted")
    monkeypatch.setattr(settings, "DEMO_PACING_SCALE", 0.0)
    assert pacing.typing_pause_seconds("case-1") == 0.0
    assert pacing.step_pause_seconds(0, "case-1") == 0.0
    assert pacing.token_pause_seconds("Refund.", "case-1", 0) == 0.0

    monkeypatch.setattr(settings, "DEMO_PACING_SCALE", 1.0)
    t_pause = pacing.typing_pause_seconds("case-42")
    s_pause = pacing.step_pause_seconds(1, "case-42")
    w_pause = pacing.token_pause_seconds("Approved", "case-42", 2)
    p_pause = pacing.token_pause_seconds("Approved.", "case-42", 3)
    assert 0.6 <= t_pause <= 1.2
    assert 0.7 <= s_pause <= 1.6
    assert 0.05 <= w_pause <= 0.35
    assert p_pause > w_pause


def test_demo_auth_mode_personas_and_login_guards(
    client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENV", "testing")
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "scripted")

    seed_demo_dataset(db)

    mode_res = client.get("/api/v1/auth/mode")
    assert mode_res.status_code == 200
    assert mode_res.json() == {"demo_mode": True, "llm_provider": "scripted"}

    personas_res = client.get("/api/v1/auth/demo-personas")
    assert personas_res.status_code == 200
    payload = personas_res.json()
    assert payload["demo_mode"] is True
    assert len(payload["sellers"]) >= 5
    assert len(payload["buyers"]) >= 10
    serialized = json.dumps(payload).lower()
    assert "password" not in serialized

    # Login as seeded buyer persona via guarded demo-login
    target_buyer = payload["buyers"][0]
    login_res = client.post(
        "/api/v1/auth/demo-login",
        json={"email": target_buyer["email"], "role": "buyer"},
    )
    assert login_res.status_code == 200
    assert "sr_session" in login_res.cookies
    assert "sr_csrf" in login_res.cookies
    assert login_res.json()["user"]["email"] == target_buyer["email"]

    audit = (
        db.query(AuditLog)
        .filter(AuditLog.action == "auth.demo_login")
        .order_by(AuditLog.created_at.desc())
        .first()
    )
    assert audit is not None

    # Non-demo email refused
    bad_email_res = client.post(
        "/api/v1/auth/demo-login",
        json={"email": "outsider@example.com", "role": "buyer"},
    )
    assert bad_email_res.status_code == 403

    # Disabled when DEMO_MODE=false
    monkeypatch.setattr(settings, "DEMO_MODE", False)
    assert client.get("/api/v1/auth/demo-personas").status_code == 404
    assert (
        client.post(
            "/api/v1/auth/demo-login",
            json={"email": target_buyer["email"], "role": "buyer"},
        ).status_code
        == 404
    )
    assert client.get("/api/v1/auth/mode").json()["demo_mode"] is False

    # Disabled in production even if DEMO_MODE tampered in memory
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    monkeypatch.setattr(settings, "ENV", "production")
    assert client.get("/api/v1/auth/demo-personas").status_code == 404
    assert (
        client.post(
            "/api/v1/auth/demo-login",
            json={"email": target_buyer["email"], "role": "buyer"},
        ).status_code
        == 404
    )


def test_deferred_case_creation_and_sse_streaming(
    client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENV", "testing")
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "scripted")
    monkeypatch.setattr(settings, "DEMO_PACING_SCALE", 0.0)

    seed_demo_dataset(db)

    # Log in as seeded buyer B1 (Aarav / Ananya) via demo-login
    personas = client.get("/api/v1/auth/demo-personas").json()
    b1 = personas["buyers"][0]
    login_res = client.post(
        "/api/v1/auth/demo-login",
        json={"email": b1["email"], "role": "buyer"},
    )
    assert login_res.status_code == 200
    csrf = login_res.cookies.get("sr_csrf")
    headers = {"X-CSRF-Token": csrf}

    # Find an eligible delivered order without an open case (or create one quickly)
    buyer_row = db.query(Buyer).filter(Buyer.id == b1["buyer_id"]).first()
    seller = db.query(Seller).filter(Seller.status == "active").first()
    assert buyer_row is not None and seller is not None
    order = Order(
        id=str(uuid.uuid4()),
        seller_id=seller.id,
        buyer_id=buyer_row.id,
        order_number="ORD-STREAM-101",
        order_date=datetime.now(UTC) - timedelta(days=2),
        total_amount=99900,
        currency="INR",
        payment_method="upi",
        payment_status="paid",
        order_status="delivered",
        items=[{"title": "Copper Kettle", "sku": "CK-01", "quantity": 1, "unit_price_minor": 99900}],
        shipping_address={"city": "Bengaluru", "state": "Karnataka", "pincode": "560001"},
    )
    db.add(order)
    db.commit()

    create_res = client.post(
        "/api/v1/buyer/cases",
        json={
            "order_id": order.id,
            "issue_category": "wrong_item",
            "customer_narrative": "Received wrong kettle model instead of matte brass finish.",
            "evidence_urls": [],
            "defer_resolution": True,
        },
        headers=headers,
    )
    assert create_res.status_code == 200
    case_id = create_res.json()["id"]
    assert create_res.json()["status"] == "investigating"

    # Now stream initial resolution via GET /chat/stream
    stream_res = client.get(f"/api/v1/buyer/cases/{case_id}/chat/stream")
    assert stream_res.status_code == 200
    events = _parse_sse(stream_res.text)
    ev_names = [name for name, _ in events]
    assert "investigation_step" in ev_names
    assert "decision_badge" in ev_names
    assert "agent_token" in ev_names
    assert "done" in ev_names
    step_payloads = [data for name, data in events if name == "investigation_step"]
    assert all("label" in sp for sp in step_payloads)
    done_payload = [data for name, data in events if name == "done"][-1]
    assert done_payload["source"] == "scripted"

    # Test POST /chat/stream with pacing_scale > 0 (monkeypatched sleep)
    sleep_calls: list[float] = []

    async def fake_sleep(seconds: float) -> None:
        sleep_calls.append(seconds)

    monkeypatch.setattr(settings, "DEMO_PACING_SCALE", 1.0)
    monkeypatch.setattr("app.api.v1.endpoints.buyer.chat.sleep_if_paced", fake_sleep)

    followup_stream = client.post(
        f"/api/v1/buyer/cases/{case_id}/chat/stream",
        json={"message": "kab tak paisa wapas aayega?"},
        headers=headers,
    )
    assert followup_stream.status_code == 200
    followup_events = _parse_sse(followup_stream.text)
    f_names = [n for n, _ in followup_events]
    assert "typing" in f_names
    assert "agent_token" in f_names
    assert "done" in f_names
    assert len(sleep_calls) > 0


def test_notifications_approvals_summary_policy_summary_and_directory(
    client: TestClient,
    db: Session,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "ENV", "testing")
    monkeypatch.setattr(settings, "DEMO_MODE", True)
    monkeypatch.setattr(settings, "LLM_PROVIDER", "scripted")

    seed_demo_dataset(db)
    personas = client.get("/api/v1/auth/demo-personas").json()

    # Seller login (S1 - Indori Attire, which has approvals & policy)
    s1 = personas["sellers"][0]
    s_login = client.post(
        "/api/v1/auth/demo-login",
        json={"email": s1["email"], "role": "seller"},
    )
    assert s_login.status_code == 200
    s_headers = {"X-CSRF-Token": s_login.cookies.get("sr_csrf")}

    # Seller policy includes plain_language_summary
    pol_res = client.get("/api/v1/seller/policies/active")
    assert pol_res.status_code == 200
    pol_data = pol_res.json()
    assert isinstance(pol_data.get("plain_language_summary"), list)
    assert len(pol_data["plain_language_summary"]) >= 3

    # Seller approvals include 1-click summary when pending approvals exist
    app_res = client.get("/api/v1/seller/approvals")
    assert app_res.status_code == 200
    pending_apps = app_res.json()
    assert len(pending_apps) >= 1
    assert "summary" in pending_apps[0] and pending_apps[0]["summary"] is not None
    assert "headline" in pending_apps[0]["summary"]
    assert len(pending_apps[0]["summary"].get("bullets", [])) >= 3
    # Check seller directory with include_onboarding=true shows onboarding merchant too
    dir_res = client.get("/api/v1/sellers/directory?include_onboarding=true")
    assert dir_res.status_code == 200
    dir_items = dir_res.json()
    statuses = {d["status"] for d in dir_items}
    assert "active" in statuses
    assert "onboarding" in statuses

    # Seller notifications list + read-all
    s_user = db.query(User).filter(User.email == s1["email"]).first()
    assert s_user is not None
    notif = Notification(
        id=str(uuid.uuid4()),
        user_id=s_user.id,
        seller_id=s1["seller_id"],
        event_type="approval_needed",
        title="Approval required",
        body="Manual check needed",
        source="scripted",
        is_demo=True,
    )
    db.add(notif)
    db.commit()

    n_list = client.get("/api/v1/seller/notifications")
    assert n_list.status_code == 200
    assert n_list.json()["unread_count"] >= 1

    mark_one = client.post(f"/api/v1/seller/notifications/{notif.id}/read", headers=s_headers)
    assert mark_one.status_code == 200
    assert mark_one.json()["read_at"] is not None

    # Switch to a buyer session and ensure buyer cannot mark seller notification read
    b1 = personas["buyers"][0]
    b_login = client.post(
        "/api/v1/auth/demo-login",
        json={"email": b1["email"], "role": "buyer"},
    )
    b_headers = {"X-CSRF-Token": b_login.cookies.get("sr_csrf")}
    cross = client.post(f"/api/v1/buyer/notifications/{notif.id}/read", headers=b_headers)
    assert cross.status_code == 404

    # Directory endpoint works cleanly for authenticated buyers too
    buyer_dir = client.get("/api/v1/sellers/directory?include_onboarding=true")
    assert buyer_dir.status_code == 200
    assert any(item["invited"] for item in buyer_dir.json())
