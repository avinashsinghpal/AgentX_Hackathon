from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.core.config import Settings, settings
from app.demo.responder import ScriptedResponder
from app.models.buyer import Buyer
from app.models.case import Case
from app.models.order import Order
from app.models.seller import Seller, SellerPolicy
from app.models.shipment import Shipment
from app.models.user import User
from app.services.llm.client import get_llm_client
from app.services.resolution import ResolutionService


def test_production_rejects_demo_mode():
    """Settings must reject DEMO_MODE=True in production."""
    with pytest.raises(ValueError, match="DEMO_MODE"):
        Settings(
            ENV="production",
            SECRET_KEY="a" * 32,
            AUDIT_HMAC_KEY="b" * 32,
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/db",
            DEMO_MODE=True,
        )


def test_demo_seed_endpoint_forbidden_when_demo_mode_disabled(client: TestClient):
    """POST /api/v1/seller/orders/demo-seed must return 403 when DEMO_MODE is False."""
    reg_res = client.post(
        "/api/v1/auth/register/seller",
        json={
            "email": "demo_test_seller@test.com",
            "password": "Password123!",
            "full_name": "Demo Seller",
            "store_name": "Demo Store",
        },
    )
    token = reg_res.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # Temporarily set DEMO_MODE = False
    original_demo_mode = getattr(settings, "DEMO_MODE", False)
    original_seed_demo = getattr(settings, "SEED_DEMO", False)
    try:
        settings.DEMO_MODE = False
        settings.SEED_DEMO = False
        res = client.post("/api/v1/seller/orders/demo-seed", headers=headers)
        assert res.status_code == 403
        data = res.json()
        assert data.get("code") == "DEMO_MODE_DISABLED" or "disabled" in str(data).lower()
    finally:
        settings.DEMO_MODE = original_demo_mode
        settings.SEED_DEMO = original_seed_demo


def test_demo_seed_endpoint_forbidden_in_production(client: TestClient):
    """POST /api/v1/seller/orders/demo-seed must return 403 when ENV is production."""
    reg_res = client.post(
        "/api/v1/auth/register/seller",
        json={
            "email": "demo_prod_seller@test.com",
            "password": "Password123!",
            "full_name": "Demo Prod Seller",
            "store_name": "Demo Prod Store",
        },
    )
    token = reg_res.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    original_env = settings.ENV
    try:
        settings.ENV = "production"
        res = client.post("/api/v1/seller/orders/demo-seed", headers=headers)
        assert res.status_code == 403
    finally:
        settings.ENV = original_env


def test_staging_rejects_demo_mode():
    """Settings must reject DEMO_MODE=True in staging."""
    with pytest.raises(ValueError, match="DEMO_MODE"):
        Settings(
            ENV="staging",
            SECRET_KEY="a" * 32,
            AUDIT_HMAC_KEY="b" * 32,
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/db",
            DEMO_MODE=True,
        )


def test_production_rejects_scripted_provider():
    """Settings must reject LLM_PROVIDER='scripted' in production."""
    with pytest.raises(ValueError, match="scripted|DEMO_MODE"):
        Settings(
            ENV="production",
            SECRET_KEY="a" * 32,
            AUDIT_HMAC_KEY="b" * 32,
            DATABASE_URL="postgresql+psycopg://user:pass@localhost:5432/db",
            LLM_PROVIDER="scripted",
        )


def test_scripted_provider_requires_demo_mode():
    """Settings must reject LLM_PROVIDER='scripted' when DEMO_MODE is False."""
    with pytest.raises(ValueError, match="DEMO_MODE"):
        Settings(
            ENV="development",
            LLM_PROVIDER="scripted",
            DEMO_MODE=False,
        )


def test_get_llm_client_enforces_demo_mode_for_scripted():
    """get_llm_client returns ScriptedResponder only when DEMO_MODE=True and non-prod."""
    orig_env = settings.ENV
    orig_demo = settings.DEMO_MODE
    orig_provider = settings.LLM_PROVIDER
    try:
        settings.ENV = "testing"
        settings.DEMO_MODE = True
        settings.LLM_PROVIDER = "scripted"
        assert isinstance(get_llm_client(), ScriptedResponder)

        settings.DEMO_MODE = False
        with pytest.raises(ValueError, match="DEMO_MODE"):
            get_llm_client()
    finally:
        settings.ENV = orig_env
        settings.DEMO_MODE = orig_demo
        settings.LLM_PROVIDER = orig_provider


@pytest.mark.asyncio
async def test_resolution_persists_scripted_source_marker(db: Session):
    """ResolutionService executes the real pipeline and records source='scripted'."""
    now = datetime.now(UTC)

    seller_user = User(
        email="scripted_seller@example.org",
        full_name="Scripted Seller",
        password_hash="h",
        role="seller",
        is_active=True,
    )
    buyer_user = User(
        email="scripted_buyer@example.org",
        full_name="Scripted Buyer",
        password_hash="h",
        role="buyer",
        is_active=True,
    )
    db.add_all([seller_user, buyer_user])
    db.flush()

    seller = Seller(user_id=seller_user.id, store_name="Scripted Store", status="active")
    buyer = Buyer(user_id=buyer_user.id, preferred_language="en")
    db.add_all([seller, buyer])
    db.flush()

    db.add(
        SellerPolicy(
            seller_id=seller.id,
            version=1,
            is_active=True,
            policy_yaml="returns:\n  window_days: 7\nrefunds:\n  auto_approve_max_amount: 2000\n",
            parsed_rules={
                "returns": {"window_days": 7},
                "refunds": {"auto_approve_max_amount": 2000},
            },
        )
    )
    order = Order(
        seller_id=seller.id,
        buyer_id=buyer.id,
        order_number="ORD-SCR-1001",
        order_date=now - timedelta(days=4),
        total_amount=149000,
        currency="INR",
        payment_method="upi",
        payment_status="paid",
        order_status="delivered",
        items=[
            {
                "item_id": "item-1",
                "title": "Handloom Cotton Kurta",
                "quantity": 1,
                "unit_price": 149000,
                "total_price": 149000,
                "category": "apparel",
            }
        ],
        shipping_address={"city": "Bengaluru", "pincode": "560001"},
    )
    db.add(order)
    db.flush()

    db.add(
        Shipment(
            order_id=order.id,
            courier_partner="Delhivery",
            tracking_number="AWB-SCR-1001",
            awb="AWB-SCR-1001",
            dispatch_pincode="560001",
            destination_pincode="400001",
            status="delivered",
            actual_delivery_date=now - timedelta(days=2),
        )
    )
    case = Case(
        case_number="CASE-SCR-1001",
        order_id=order.id,
        buyer_id=buyer.id,
        seller_id=seller.id,
        issue_category="return",
        customer_narrative="Size does not fit, requesting return within window.",
        status="open",
    )
    db.add(case)
    db.commit()

    service = ResolutionService(llm_client=ScriptedResponder())
    outcome = await service.resolve_case(db, case.id)

    assert outcome.badge == "executed"
    assert outcome.message is not None
    assert outcome.message.source == "scripted"
    assert order.order_number in outcome.message.message


def test_phase1_migration_upgrade_and_downgrade(tmp_path):
    """Alembic migration e7f1a2b3c4d5 downgrades and re-upgrades cleanly on SQLite."""
    from pathlib import Path

    from alembic import command
    from alembic.config import Config
    from sqlalchemy import create_engine, inspect

    import app.models  # noqa: F401
    from app.db.base import Base

    db_path = tmp_path / "mig_test.db"
    cfg = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
    cfg.set_main_option(
        "script_location",
        str(Path(__file__).resolve().parent.parent / "alembic"),
    )
    orig_db_url = settings.DATABASE_URL
    settings.DATABASE_URL = f"sqlite:///{db_path}"
    try:
        engine = create_engine(settings.DATABASE_URL)
        Base.metadata.create_all(bind=engine)
        command.stamp(cfg, "head")

        insp = inspect(engine)
        assert "notifications" in insp.get_table_names()
        assert "source" in {c["name"] for c in insp.get_columns("case_messages")}
        assert "preferred_language" in {c["name"] for c in insp.get_columns("buyers")}

        command.downgrade(cfg, "d4a9e2c7f1b5")
        engine.dispose()
        engine2 = create_engine(settings.DATABASE_URL)
        insp2 = inspect(engine2)
        assert "notifications" not in insp2.get_table_names()
        assert "source" not in {c["name"] for c in insp2.get_columns("case_messages")}
        assert "preferred_language" not in {c["name"] for c in insp2.get_columns("buyers")}
        engine2.dispose()

        command.upgrade(cfg, "head")
        engine3 = create_engine(settings.DATABASE_URL)
        insp3 = inspect(engine3)
        assert "notifications" in insp3.get_table_names()
        assert "source" in {c["name"] for c in insp3.get_columns("case_messages")}
        assert "preferred_language" in {c["name"] for c in insp3.get_columns("buyers")}
        engine3.dispose()
    finally:
        settings.DATABASE_URL = orig_db_url



