"""Seeded demo buyer and seller personas (fictional, reserved domains, INR)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from app.schemas.policy import (
    DamageClaimsPolicy,
    DelaysPolicy,
    FraudChecksPolicy,
    PolicySchema,
    RefundsPolicy,
    ReturnsPolicy,
)


@dataclass(frozen=True)
class SellerPersonaSpec:
    persona_id: str
    email: str
    full_name: str
    store_name: str
    store_url: str
    city: str
    state: str
    pincode: str
    tagline: str
    status: str  # "active" | "onboarding"
    onboarding_step: int
    warehouse_pincodes: tuple[str, ...]
    serviceable_pincodes: tuple[str, ...]
    courier_partners: tuple[str, ...]
    cod_enabled: bool
    policy: PolicySchema | None = None
    historical_policy_count: int = 1


@dataclass(frozen=True)
class BuyerPersonaSpec:
    persona_id: str
    email: str
    full_name: str
    city: str
    state: str
    pincode: str
    preferred_language: str  # "en" | "hi" | "hinglish"
    role_summary: str
    scenario_tags: tuple[str, ...] = field(default_factory=tuple)


DEMO_SELLERS: tuple[SellerPersonaSpec, ...] = (
    SellerPersonaSpec(
        persona_id="S1",
        email="kaveri.looms@example.com",
        full_name="Raghavendra Rao",
        store_name="Kaveri Looms",
        store_url="https://kaveri-looms.example.com",
        city="Bengaluru",
        state="Karnataka",
        pincode="560001",
        tagline="Handwoven apparel, stoles, and everyday natural textiles",
        status="active",
        onboarding_step=5,
        warehouse_pincodes=("560001", "560103"),
        serviceable_pincodes=("*",),
        courier_partners=("SwiftParcel Logistics", "Deccan Express"),
        cod_enabled=True,
        policy=PolicySchema(
            version=1,
            currency="INR",
            returns=ReturnsPolicy(
                window_days=14,
                non_returnable_categories=["innerwear", "perishables"],
                return_shipping_paid_by="seller",
            ),
            refunds=RefundsPolicy(
                auto_approve_up_to=2000,
                require_seller_approval_above=2000,
                cod_refund_method="store_credit",
                instant_refund_without_return_threshold=600,
            ),
            delays=DelaysPolicy(
                notify_after_days_late=2,
                allow_return_if_late_days_at_least=4,
                compensation_per_day_late=150,
                max_delay_compensation=500,
            ),
            damage_claims=DamageClaimsPolicy(
                require_photo=True,
                report_within_days=3,
                auto_replacement_under_amount=1500,
                require_warehouse_inspection_above=5000,
            ),
            fraud_checks=FraudChecksPolicy(
                max_refunds_per_buyer_per_30_days=3,
                require_seller_approval_if_exceeded=True,
            ),
        ),
    ),
    SellerPersonaSpec(
        persona_id="S2",
        email="sahyadri.audio@example.com",
        full_name="Devika Deshpande",
        store_name="Sahyadri Audio Craft",
        store_url="https://sahyadri-audio.example.com",
        city="Pune",
        state="Maharashtra",
        pincode="411001",
        tagline="Studio headphones, DAC adapters, and acoustic accessories",
        status="active",
        onboarding_step=5,
        warehouse_pincodes=("411001", "411014"),
        serviceable_pincodes=("*",),
        courier_partners=("MetroCargo Express", "SwiftParcel Logistics"),
        cod_enabled=True,
        policy=PolicySchema(
            version=2,
            currency="INR",
            returns=ReturnsPolicy(
                window_days=10,
                non_returnable_categories=["perishables", "ear_tips"],
                return_shipping_paid_by="seller",
            ),
            refunds=RefundsPolicy(
                auto_approve_up_to=3000,
                require_seller_approval_above=3000,
                cod_refund_method="store_credit",
                instant_refund_without_return_threshold=500,
            ),
            delays=DelaysPolicy(
                notify_after_days_late=2,
                compensation_per_day_late=200,
                max_delay_compensation=600,
            ),
            damage_claims=DamageClaimsPolicy(
                require_photo=True,
                report_within_days=3,
                auto_replacement_under_amount=2000,
                require_warehouse_inspection_above=6000,
            ),
            fraud_checks=FraudChecksPolicy(
                max_refunds_per_buyer_per_30_days=3,
                require_seller_approval_if_exceeded=True,
                high_value_order_threshold=6000,
            ),
        ),
        historical_policy_count=2,
    ),
    SellerPersonaSpec(
        persona_id="S3",
        email="nilgiri.pantry@example.com",
        full_name="Lakshmi Menon",
        store_name="Nilgiri Pantry Co.",
        store_url="https://nilgiri-pantry.example.com",
        city="Kochi",
        state="Kerala",
        pincode="682001",
        tagline="Small-batch pantry jars, filter coffee tins, and cold-pressed oils",
        status="active",
        onboarding_step=5,
        warehouse_pincodes=("682001", "682018"),
        serviceable_pincodes=("*",),
        courier_partners=("Deccan Express", "GatiLine Courier"),
        cod_enabled=True,
        policy=PolicySchema(
            version=1,
            currency="INR",
            returns=ReturnsPolicy(
                window_days=7,
                non_returnable_categories=["perishables", "innerwear"],
                return_shipping_paid_by="seller",
            ),
            refunds=RefundsPolicy(
                auto_approve_up_to=1500,
                require_seller_approval_above=1500,
                cod_refund_method="store_credit",
                instant_refund_without_return_threshold=500,
            ),
            delays=DelaysPolicy(
                notify_after_days_late=2,
                compensation_per_day_late=100,
                max_delay_compensation=300,
            ),
            damage_claims=DamageClaimsPolicy(
                require_photo=True,
                report_within_days=2,
                auto_replacement_under_amount=1200,
                require_warehouse_inspection_above=3000,
            ),
            fraud_checks=FraudChecksPolicy(
                max_refunds_per_buyer_per_30_days=3,
                require_seller_approval_if_exceeded=True,
            ),
        ),
    ),
    SellerPersonaSpec(
        persona_id="S4",
        email="deccan.home@example.com",
        full_name="Farhan Qureshi",
        store_name="Deccan Home Studio",
        store_url="https://deccan-home.example.com",
        city="Hyderabad",
        state="Telangana",
        pincode="500001",
        tagline="Hand-glazed stoneware, brass table lamps, and serveware",
        status="active",
        onboarding_step=5,
        warehouse_pincodes=("500001", "500032"),
        serviceable_pincodes=("500001", "500032", "560001", "400001", "411001"),
        courier_partners=("Deccan Express", "SwiftParcel Logistics"),
        cod_enabled=True,
        policy=PolicySchema(
            version=1,
            currency="INR",
            returns=ReturnsPolicy(
                window_days=10,
                non_returnable_categories=["perishables", "custom_monogram"],
                return_shipping_paid_by="seller",
            ),
            refunds=RefundsPolicy(
                auto_approve_up_to=2000,
                require_seller_approval_above=2000,
                cod_refund_method="store_credit",
                instant_refund_without_return_threshold=500,
            ),
            delays=DelaysPolicy(
                notify_after_days_late=2,
                allow_return_if_late_days_at_least=4,
                compensation_per_day_late=150,
                max_delay_compensation=450,
            ),
            damage_claims=DamageClaimsPolicy(
                require_photo=True,
                report_within_days=3,
                auto_replacement_under_amount=1500,
                require_warehouse_inspection_above=5000,
            ),
            fraud_checks=FraudChecksPolicy(
                max_refunds_per_buyer_per_30_days=3,
                require_seller_approval_if_exceeded=True,
            ),
        ),
    ),
    SellerPersonaSpec(
        persona_id="S5",
        email="aarav.cycles@example.com",
        full_name="Aarav Singhania",
        store_name="Aarav Cycle Works",
        store_url="https://aarav-cycles.example.com",
        city="Jaipur",
        state="Rajasthan",
        pincode="302001",
        tagline="Commuter bicycles, helmets, and pannier racks (onboarding)",
        status="onboarding",
        onboarding_step=2,
        warehouse_pincodes=("302001",),
        serviceable_pincodes=("302001", "110001"),
        courier_partners=("MetroCargo Express",),
        cod_enabled=False,
        policy=None,
    ),
    SellerPersonaSpec(
        persona_id="S6",
        email="vindhya.appliances@example.com",
        full_name="Nikhil Parekh",
        store_name="Vindhya Smart Appliances",
        store_url="https://vindhya-appliances.example.com",
        city="Ahmedabad",
        state="Gujarat",
        pincode="380001",
        tagline="Desk air purifiers, espresso grinders, and kitchen appliances",
        status="active",
        onboarding_step=5,
        warehouse_pincodes=("380001", "380015"),
        serviceable_pincodes=("*",),
        courier_partners=("MetroCargo Express", "GatiLine Courier"),
        cod_enabled=True,
        policy=PolicySchema(
            version=1,
            currency="INR",
            returns=ReturnsPolicy(
                window_days=15,
                non_returnable_categories=["perishables", "innerwear"],
                return_shipping_paid_by="seller",
            ),
            refunds=RefundsPolicy(
                auto_approve_up_to=5000,
                require_seller_approval_above=5000,
                cod_refund_method="store_credit",
                instant_refund_without_return_threshold=800,
            ),
            delays=DelaysPolicy(
                notify_after_days_late=3,
                compensation_per_day_late=200,
                max_delay_compensation=600,
            ),
            damage_claims=DamageClaimsPolicy(
                require_photo=True,
                report_within_days=3,
                auto_replacement_under_amount=2500,
                require_warehouse_inspection_above=10000,
            ),
            fraud_checks=FraudChecksPolicy(
                max_refunds_per_buyer_per_30_days=3,
                require_seller_approval_if_exceeded=True,
                high_value_order_threshold=10000,
            ),
        ),
    ),
    SellerPersonaSpec(
        persona_id="S7",
        email="malabar.textiles@example.com",
        full_name="Suresh Sundaram",
        store_name="Malabar Textile House",
        store_url="https://malabar-textiles.example.com",
        city="Chennai",
        state="Tamil Nadu",
        pincode="600001",
        tagline="Combed cotton bedsheets, bath towels, and cushion covers",
        status="active",
        onboarding_step=5,
        warehouse_pincodes=("600001", "600028"),
        serviceable_pincodes=("*",),
        courier_partners=("Deccan Express", "SwiftParcel Logistics"),
        cod_enabled=True,
        policy=PolicySchema(
            version=1,
            currency="INR",
            returns=ReturnsPolicy(
                window_days=7,
                non_returnable_categories=["perishables", "innerwear"],
                return_shipping_paid_by="seller",
            ),
            refunds=RefundsPolicy(
                auto_approve_up_to=2500,
                require_seller_approval_above=2500,
                cod_refund_method="bank_transfer",
                instant_refund_without_return_threshold=500,
            ),
            delays=DelaysPolicy(
                notify_after_days_late=2,
                compensation_per_day_late=125,
                max_delay_compensation=500,
            ),
            damage_claims=DamageClaimsPolicy(
                require_photo=True,
                report_within_days=2,
                auto_replacement_under_amount=1500,
            ),
            fraud_checks=FraudChecksPolicy(
                max_refunds_per_buyer_per_30_days=3,
                require_seller_approval_if_exceeded=True,
            ),
        ),
    ),
    SellerPersonaSpec(
        persona_id="S8",
        email="konkan.spice@example.com",
        full_name="pallavi.sawant".replace(".", " ").title(),
        store_name="Konkan Spice & Tea",
        store_url="https://konkan-spice.example.com",
        city="Mumbai",
        state="Maharashtra",
        pincode="400001",
        tagline="Estate loose-leaf teas, whole spices, and brass infusers",
        status="active",
        onboarding_step=5,
        warehouse_pincodes=("400001", "400050"),
        serviceable_pincodes=("*",),
        courier_partners=("SwiftParcel Logistics", "GatiLine Courier"),
        cod_enabled=True,
        policy=PolicySchema(
            version=1,
            currency="INR",
            returns=ReturnsPolicy(
                window_days=10,
                non_returnable_categories=["perishables", "innerwear"],
                return_shipping_paid_by="seller",
            ),
            refunds=RefundsPolicy(
                auto_approve_up_to=1500,
                require_seller_approval_above=1500,
                cod_refund_method="store_credit",
                instant_refund_without_return_threshold=400,
            ),
            delays=DelaysPolicy(
                notify_after_days_late=2,
                compensation_per_day_late=100,
                max_delay_compensation=400,
            ),
            damage_claims=DamageClaimsPolicy(
                require_photo=True,
                report_within_days=2,
                auto_replacement_under_amount=1200,
            ),
            fraud_checks=FraudChecksPolicy(
                max_refunds_per_buyer_per_30_days=3,
                require_seller_approval_if_exceeded=True,
            ),
        ),
    ),
)


DEMO_BUYERS: tuple[BuyerPersonaSpec, ...] = (
    BuyerPersonaSpec(
        persona_id="B1",
        email="ananya.sharma@example.org",
        full_name="Ananya Sharma",
        city="Bengaluru",
        state="Karnataka",
        pincode="560103",
        preferred_language="en",
        role_summary="Regular buyer: auto-refund, delay credit, connector retry",
        scenario_tags=(
            "auto_refund_within_ceiling",
            "return_eligible",
            "delay_proactive_credit",
            "connector_failure",
        ),
    ),
    BuyerPersonaSpec(
        persona_id="B2",
        email="rohan.kulkarni@example.org",
        full_name="Rohan Kulkarni",
        city="Pune",
        state="Maharashtra",
        pincode="411004",
        preferred_language="en",
        role_summary="Tests pre-shipment cancellation and non-returnable items",
        scenario_tags=("cancellation_pre_shipment", "non_returnable_item"),
    ),
    BuyerPersonaSpec(
        persona_id="B3",
        email="priya.verma@example.org",
        full_name="Priya Verma",
        city="Lucknow",
        state="Uttar Pradesh",
        pincode="226001",
        preferred_language="hi",
        role_summary="Hindi (Devanagari) buyer with resolved & open apparel cases",
        scenario_tags=("multilingual_hi",),
    ),
    BuyerPersonaSpec(
        persona_id="B4",
        email="vikram.joshi@example.org",
        full_name="Vikram Joshi",
        city="Jaipur",
        state="Rajasthan",
        pincode="302001",
        preferred_language="hinglish",
        role_summary="Hinglish buyer: COD store credit & short delay threshold",
        scenario_tags=("cod_store_credit", "delay_threshold_not_met", "multilingual_hinglish"),
    ),
    BuyerPersonaSpec(
        persona_id="B5",
        email="meera.iyer@example.org",
        full_name="Meera Iyer",
        city="Chennai",
        state="Tamil Nadu",
        pincode="600018",
        preferred_language="en",
        role_summary="High-value buyer triggering merchant approval queue",
        scenario_tags=("above_ceiling_needs_approval", "approval_approved_by_seller"),
    ),
    BuyerPersonaSpec(
        persona_id="B6",
        email="kabir.raina@example.org",
        full_name="Kabir Raina",
        city="Srinagar",
        state="Jammu & Kashmir",
        pincode="190001",
        preferred_language="en",
        role_summary="Out-of-zone PIN & pending approval rejection demo",
        scenario_tags=("non_serviceable_pin", "approval_rejected_by_seller"),
    ),
    BuyerPersonaSpec(
        persona_id="B7",
        email="sneha.patel@example.org",
        full_name="Sneha Patel",
        city="Vadodara",
        state="Gujarat",
        pincode="390001",
        preferred_language="hinglish",
        role_summary="Damaged pantry jar photo-triage vs photo-attached claim",
        scenario_tags=("damage_needs_photo", "damage_with_photo"),
    ),
    BuyerPersonaSpec(
        persona_id="B8",
        email="arjun.reddy@example.org",
        full_name="Arjun Reddy",
        city="Hyderabad",
        state="Telangana",
        pincode="500032",
        preferred_language="en",
        role_summary="Duplicate claim guard & existing refund reference check",
        scenario_tags=("duplicate_claim",),
    ),
    BuyerPersonaSpec(
        persona_id="B9",
        email="divya.menon@example.org",
        full_name="Divya Menon",
        city="Kochi",
        state="Kerala",
        pincode="682018",
        preferred_language="en",
        role_summary="Pending store invite link ready to accept",
        scenario_tags=("invite_pending",),
    ),
    BuyerPersonaSpec(
        persona_id="B10",
        email="sanjay.tiwari@example.org",
        full_name="Sanjay Tiwari",
        city="Bhopal",
        state="Madhya Pradesh",
        pincode="462001",
        preferred_language="hi",
        role_summary="Hindi buyer: expired return window & shipped order cancel",
        scenario_tags=("return_window_expired", "cancellation_post_shipment"),
    ),
    BuyerPersonaSpec(
        persona_id="B11",
        email="maya.deshmukh@example.org",
        full_name="Maya Deshmukh",
        city="Nagpur",
        state="Maharashtra",
        pincode="440001",
        preferred_language="en",
        role_summary="Unlinked order ORD-S8-8099 available to claim via order lookup",
        scenario_tags=("unlinked_order",),
    ),
    BuyerPersonaSpec(
        persona_id="B12",
        email="tarun.khanna@example.org",
        full_name="Tarun Khanna",
        city="Chandigarh",
        state="Chandigarh",
        pincode="160001",
        preferred_language="en",
        role_summary="4 recent refunds in 30 days: exceeds fraud check threshold",
        scenario_tags=("fraud_threshold_exceeded",),
    ),
    BuyerPersonaSpec(
        persona_id="B13",
        email="nandini.rao@example.org",
        full_name="Nandini Rao",
        city="Mumbai",
        state="Maharashtra",
        pincode="400050",
        preferred_language="en",
        role_summary="Conflicting courier weight scan on high-value appliance claim",
        scenario_tags=("conflicting_data",),
    ),
)


def list_demo_personas() -> dict[str, list[dict[str, Any]]]:
    """Return safe public metadata for DemoAccountSelector (zero credentials)."""
    return {
        "sellers": [
            {
                "persona_id": s.persona_id,
                "email": s.email,
                "full_name": s.full_name,
                "store_name": s.store_name,
                "city": s.city,
                "status": s.status,
                "tagline": s.tagline,
            }
            for s in DEMO_SELLERS
        ],
        "buyers": [
            {
                "persona_id": b.persona_id,
                "email": b.email,
                "full_name": b.full_name,
                "city": b.city,
                "preferred_language": b.preferred_language,
                "role_summary": b.role_summary,
                "scenario_tags": list(b.scenario_tags),
            }
            for b in DEMO_BUYERS
        ],
    }

