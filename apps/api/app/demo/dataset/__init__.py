"""Demo dataset personas, declarative scenario fixtures, and deterministic seeder."""

from app.demo.dataset.personas import (
    DEMO_BUYERS,
    DEMO_SELLERS,
    BuyerPersonaSpec,
    SellerPersonaSpec,
    list_demo_personas,
)
from app.demo.dataset.scenarios import (
    DEMO_CASES,
    DEMO_NOTIFICATIONS,
    DEMO_ORDERS,
    DEMO_PENDING_INVITE_TOKEN,
)
from app.demo.dataset.seeder import (
    DemoSeedSummary,
    reset_demo_dataset,
    seed_demo_dataset,
    verify_demo_dataset,
)

__all__ = [
    "BuyerPersonaSpec",
    "DEMO_BUYERS",
    "DEMO_CASES",
    "DEMO_NOTIFICATIONS",
    "DEMO_ORDERS",
    "DEMO_PENDING_INVITE_TOKEN",
    "DEMO_SELLERS",
    "DemoSeedSummary",
    "SellerPersonaSpec",
    "list_demo_personas",
    "reset_demo_dataset",
    "seed_demo_dataset",
    "verify_demo_dataset",
]

