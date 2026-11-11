from fastapi.testclient import TestClient
import pytest

from app.core.config import Settings, settings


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
