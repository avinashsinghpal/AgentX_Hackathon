"""Declarative INR scenario orders, shipments, historical cases, and notifications."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class OrderItemSpec:
    sku: str
    title: str
    quantity: int
    unit_price_minor: int
    returnable: bool = True
    category: str = "general"


@dataclass(frozen=True)
class TrackingEventSpec:
    hours_after_order: int
    status: str
    location: str
    description: str


@dataclass(frozen=True)
class OrderSpec:
    order_number: str
    seller_id_key: str  # S1..S8
    buyer_id_key: str | None  # B1..B13 or None for unlinked
    customer_email: str
    order_days_ago: int
    payment_method: str  # "prepaid" | "cod"
    payment_status: str  # "captured" | "paid" | "cod_pending" | "refunded"
    order_status: str  # "placed" | "shipped" | "delivered" | "returned"
    items: tuple[OrderItemSpec, ...]
    courier_partner: str | None = "SwiftParcel Logistics"
    tracking_number: str | None = None
    dispatch_pincode: str = "560001"
    destination_pincode: str = "560103"
    destination_city: str = "Bengaluru"
    destination_state: str = "Karnataka"
    shipment_status: str | None = "delivered"  # None when order_status == "placed"
    promised_days_ago: int | None = None
    delivered_days_ago: int | None = None
    tracking_events: tuple[TrackingEventSpec, ...] = field(default_factory=tuple)
    scenario_tag: str = "historical"


@dataclass(frozen=True)
class HistoricalCaseSpec:
    case_number: str
    order_number: str
    issue_category: str
    customer_narrative: str
    status: str  # "resolved" | "pending_approval" | "rejected" | "investigating"
    decision: str | None  # "executed" | "needs_approval" | "not_eligible"
    days_ago: int
    resolution_type: str | None = None
    seed_evidence_filename: str | None = None
    # Outcome artifacts
    action_type: str | None = None  # "refund" | "wallet_credit" | "return_label"
    action_status: str | None = None  # "succeeded" | "failed"
    action_ref: str | None = None
    approval_status: str | None = None  # "pending" | "approved" | "rejected"
    approval_reason: str | None = None
    seller_notes: str | None = None
    agent_reply: str = ""
    seller_reply: str | None = None
    evaluate_real_policy: bool = True
    scenario_tag: str = "historical"


@dataclass(frozen=True)
class NotificationSpec:
    user_email: str
    seller_key: str | None
    case_number: str | None
    event_type: str
    title: str
    body: str
    hours_ago: int
    read: bool = False


# ==============================================================================
# Live interactive & historical orders (all amounts in paise, 1 INR = 100 paise)
# ==============================================================================

DEMO_ORDERS: tuple[OrderSpec, ...] = (
    # --- S1 (Kaveri Looms) ---
    OrderSpec(
        order_number="ORD-S1-1001",
        seller_id_key="S1",
        buyer_id_key="B1",
        customer_email="ananya.sharma@example.org",
        order_days_ago=6,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="KVL-KRT-101",
                title="Handloom Indigo Cotton Kurta",
                quantity=1,
                unit_price_minor=129000,
                category="apparel",
            ),
        ),
        courier_partner="SwiftParcel Logistics",
        tracking_number="SWP-1001-IN",
        dispatch_pincode="560001",
        destination_pincode="560103",
        destination_city="Bengaluru",
        destination_state="Karnataka",
        shipment_status="delivered",
        promised_days_ago=3,
        delivered_days_ago=3,
        scenario_tag="auto_refund_within_ceiling",
    ),
    OrderSpec(
        order_number="ORD-S1-1002",
        seller_id_key="S1",
        buyer_id_key="B1",
        customer_email="ananya.sharma@example.org",
        order_days_ago=7,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="KVL-STL-102",
                title="Woven Linen Wrap Stole",
                quantity=1,
                unit_price_minor=189000,
                category="apparel",
            ),
        ),
        courier_partner="Deccan Express",
        tracking_number="DEC-1002-IN",
        dispatch_pincode="560001",
        destination_pincode="560103",
        destination_city="Bengaluru",
        destination_state="Karnataka",
        shipment_status="delivered",
        promised_days_ago=4,
        delivered_days_ago=4,
        scenario_tag="return_eligible",
    ),
    OrderSpec(
        order_number="ORD-S1-1003",
        seller_id_key="S1",
        buyer_id_key="B2",
        customer_email="rohan.kulkarni@example.org",
        order_days_ago=1,
        payment_method="prepaid",
        payment_status="captured",
        order_status="placed",
        items=(
            OrderItemSpec(
                sku="KVL-SHT-103",
                title="Khadi Mandarin Collar Shirt",
                quantity=1,
                unit_price_minor=145000,
                category="apparel",
            ),
        ),
        courier_partner=None,
        tracking_number=None,
        dispatch_pincode="560001",
        destination_pincode="411004",
        destination_city="Pune",
        destination_state="Maharashtra",
        shipment_status=None,
        scenario_tag="cancellation_pre_shipment",
    ),
    OrderSpec(
        order_number="ORD-S1-1004",
        seller_id_key="S1",
        buyer_id_key="B1",
        customer_email="ananya.sharma@example.org",
        order_days_ago=8,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="KVL-DP-104",
                title="Block-Print Silk Dupatta",
                quantity=1,
                unit_price_minor=165000,
                category="apparel",
            ),
        ),
        courier_partner="SwiftParcel Logistics",
        tracking_number="SWP-1004-IN",
        dispatch_pincode="560001",
        destination_pincode="560103",
        destination_city="Bengaluru",
        destination_state="Karnataka",
        shipment_status="delivered",
        promised_days_ago=5,
        delivered_days_ago=5,
        scenario_tag="connector_failure",
    ),
    OrderSpec(
        order_number="ORD-S1-1005",
        seller_id_key="S1",
        buyer_id_key="B3",
        customer_email="priya.verma@example.org",
        order_days_ago=6,
        payment_method="prepaid",
        payment_status="refunded",
        order_status="returned",
        items=(
            OrderItemSpec(
                sku="KVL-SAR-105",
                title="Mulberry Cotton Woven Saree",
                quantity=1,
                unit_price_minor=179000,
                category="apparel",
            ),
        ),
        courier_partner="Deccan Express",
        tracking_number="DEC-1005-IN",
        dispatch_pincode="560001",
        destination_pincode="226001",
        destination_city="Lucknow",
        destination_state="Uttar Pradesh",
        shipment_status="delivered",
        promised_days_ago=4,
        delivered_days_ago=4,
        scenario_tag="historical_hi",
    ),
    # --- S2 (Sahyadri Audio Craft) ---
    OrderSpec(
        order_number="ORD-S2-2001",
        seller_id_key="S2",
        buyer_id_key="B5",
        customer_email="meera.iyer@example.org",
        order_days_ago=5,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="SAC-HDP-201",
                title="Planar Open-Back Studio Headphones",
                quantity=1,
                unit_price_minor=649000,
                category="audio",
            ),
        ),
        courier_partner="MetroCargo Express",
        tracking_number="MTR-2001-IN",
        dispatch_pincode="411001",
        destination_pincode="600018",
        destination_city="Chennai",
        destination_state="Tamil Nadu",
        shipment_status="delivered",
        promised_days_ago=2,
        delivered_days_ago=2,
        scenario_tag="above_ceiling_needs_approval",
    ),
    OrderSpec(
        order_number="ORD-S2-2002",
        seller_id_key="S2",
        buyer_id_key="B5",
        customer_email="meera.iyer@example.org",
        order_days_ago=9,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="SAC-DAC-202",
                title="Balanced USB-C Desktop DAC Amp",
                quantity=1,
                unit_price_minor=499000,
                category="audio",
            ),
        ),
        courier_partner="MetroCargo Express",
        tracking_number="MTR-2002-IN",
        dispatch_pincode="411001",
        destination_pincode="600018",
        destination_city="Chennai",
        destination_state="Tamil Nadu",
        shipment_status="delivered",
        promised_days_ago=5,
        delivered_days_ago=5,
        scenario_tag="approval_approved_by_seller",
    ),
    OrderSpec(
        order_number="ORD-S2-2003",
        seller_id_key="S2",
        buyer_id_key="B10",
        customer_email="sanjay.tiwari@example.org",
        order_days_ago=3,
        payment_method="prepaid",
        payment_status="captured",
        order_status="shipped",
        items=(
            OrderItemSpec(
                sku="SAC-MIC-203",
                title="Cardioid Condenser USB Microphone",
                quantity=1,
                unit_price_minor=220000,
                category="audio",
            ),
        ),
        courier_partner="SwiftParcel Logistics",
        tracking_number="SWP-2003-IN",
        dispatch_pincode="411001",
        destination_pincode="462001",
        destination_city="Bhopal",
        destination_state="Madhya Pradesh",
        shipment_status="in_transit",
        promised_days_ago=None,
        delivered_days_ago=None,
        scenario_tag="cancellation_post_shipment",
    ),
    OrderSpec(
        order_number="ORD-S2-2007",
        seller_id_key="S2",
        buyer_id_key="B8",
        customer_email="arjun.reddy@example.org",
        order_days_ago=14,
        payment_method="prepaid",
        payment_status="refunded",
        order_status="returned",
        items=(
            OrderItemSpec(
                sku="SAC-CBL-207",
                title="Braided Copper Aux Interconnect",
                quantity=1,
                unit_price_minor=119000,
                category="audio",
            ),
        ),
        courier_partner="SwiftParcel Logistics",
        tracking_number="SWP-2007-IN",
        dispatch_pincode="411001",
        destination_pincode="500032",
        destination_city="Hyderabad",
        destination_state="Telangana",
        shipment_status="delivered",
        promised_days_ago=10,
        delivered_days_ago=10,
        scenario_tag="historical_resolved_ref",
    ),
    OrderSpec(
        order_number="ORD-S2-2008",
        seller_id_key="S2",
        buyer_id_key="B8",
        customer_email="arjun.reddy@example.org",
        order_days_ago=7,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="SAC-STD-208",
                title="Isolated Desktop Monitor Stand",
                quantity=1,
                unit_price_minor=199000,
                category="audio",
            ),
        ),
        courier_partner="MetroCargo Express",
        tracking_number="MTR-2008-IN",
        dispatch_pincode="411001",
        destination_pincode="500032",
        destination_city="Hyderabad",
        destination_state="Telangana",
        shipment_status="delivered",
        promised_days_ago=4,
        delivered_days_ago=4,
        scenario_tag="duplicate_claim",
    ),
    # 4 prior refunds for B12 at S2 within 30d + 1 live claim order ORD-S2-2012
    OrderSpec(
        order_number="ORD-S2-2091",
        seller_id_key="S2",
        buyer_id_key="B12",
        customer_email="tarun.khanna@example.org",
        order_days_ago=25,
        payment_method="prepaid",
        payment_status="refunded",
        order_status="returned",
        items=(
            OrderItemSpec(
                sku="SAC-PAD-291",
                title="Velour Acoustic Ear Pads",
                quantity=1,
                unit_price_minor=79000,
                category="audio",
            ),
        ),
        courier_partner="SwiftParcel Logistics",
        tracking_number="SWP-2091-IN",
        dispatch_pincode="411001",
        destination_pincode="160001",
        destination_city="Chandigarh",
        destination_state="Chandigarh",
        shipment_status="delivered",
        promised_days_ago=22,
        delivered_days_ago=22,
        scenario_tag="fraud_history_1",
    ),
    OrderSpec(
        order_number="ORD-S2-2092",
        seller_id_key="S2",
        buyer_id_key="B12",
        customer_email="tarun.khanna@example.org",
        order_days_ago=20,
        payment_method="prepaid",
        payment_status="refunded",
        order_status="returned",
        items=(
            OrderItemSpec(
                sku="SAC-ADP-292",
                title="Quarter-Inch Gold Jack Adapter",
                quantity=1,
                unit_price_minor=49000,
                category="audio",
            ),
        ),
        courier_partner="SwiftParcel Logistics",
        tracking_number="SWP-2092-IN",
        dispatch_pincode="411001",
        destination_pincode="160001",
        destination_city="Chandigarh",
        destination_state="Chandigarh",
        shipment_status="delivered",
        promised_days_ago=17,
        delivered_days_ago=17,
        scenario_tag="fraud_history_2",
    ),
    OrderSpec(
        order_number="ORD-S2-2093",
        seller_id_key="S2",
        buyer_id_key="B12",
        customer_email="tarun.khanna@example.org",
        order_days_ago=14,
        payment_method="prepaid",
        payment_status="refunded",
        order_status="returned",
        items=(
            OrderItemSpec(
                sku="SAC-POP-293",
                title="Dual-Mesh Desk Pop Filter",
                quantity=1,
                unit_price_minor=69000,
                category="audio",
            ),
        ),
        courier_partner="MetroCargo Express",
        tracking_number="MTR-2093-IN",
        dispatch_pincode="411001",
        destination_pincode="160001",
        destination_city="Chandigarh",
        destination_state="Chandigarh",
        shipment_status="delivered",
        promised_days_ago=11,
        delivered_days_ago=11,
        scenario_tag="fraud_history_3",
    ),
    OrderSpec(
        order_number="ORD-S2-2094",
        seller_id_key="S2",
        buyer_id_key="B12",
        customer_email="tarun.khanna@example.org",
        order_days_ago=9,
        payment_method="prepaid",
        payment_status="refunded",
        order_status="returned",
        items=(
            OrderItemSpec(
                sku="SAC-CAS-294",
                title="Molded EVA Headphone Hard Case",
                quantity=1,
                unit_price_minor=99000,
                category="audio",
            ),
        ),
        courier_partner="MetroCargo Express",
        tracking_number="MTR-2094-IN",
        dispatch_pincode="411001",
        destination_pincode="160001",
        destination_city="Chandigarh",
        destination_state="Chandigarh",
        shipment_status="delivered",
        promised_days_ago=6,
        delivered_days_ago=6,
        scenario_tag="fraud_history_4",
    ),
    OrderSpec(
        order_number="ORD-S2-2012",
        seller_id_key="S2",
        buyer_id_key="B12",
        customer_email="tarun.khanna@example.org",
        order_days_ago=4,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="SAC-HDP-212",
                title="Closed-Back Monitoring Headphones",
                quantity=1,
                unit_price_minor=149000,
                category="audio",
            ),
        ),
        courier_partner="MetroCargo Express",
        tracking_number="MTR-2012-IN",
        dispatch_pincode="411001",
        destination_pincode="160001",
        destination_city="Chandigarh",
        destination_state="Chandigarh",
        shipment_status="delivered",
        promised_days_ago=2,
        delivered_days_ago=2,
        scenario_tag="fraud_threshold_exceeded",
    ),
    # --- S3 (Nilgiri Pantry Co.) ---
    OrderSpec(
        order_number="ORD-S3-3002",
        seller_id_key="S3",
        buyer_id_key="B7",
        customer_email="sneha.patel@example.org",
        order_days_ago=4,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="NLP-JAR-302",
                title="Borosilicate Pantry Storage Jar Set",
                quantity=1,
                unit_price_minor=89000,
                category="pantry_jars",
            ),
        ),
        courier_partner="Deccan Express",
        tracking_number="DEC-3002-IN",
        dispatch_pincode="682001",
        destination_pincode="390001",
        destination_city="Vadodara",
        destination_state="Gujarat",
        shipment_status="delivered",
        promised_days_ago=1,
        delivered_days_ago=1,
        scenario_tag="damage_needs_photo",
    ),
    OrderSpec(
        order_number="ORD-S3-3003",
        seller_id_key="S3",
        buyer_id_key="B7",
        customer_email="sneha.patel@example.org",
        order_days_ago=4,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="NLP-CRK-303",
                title="Glazed Ceramic Ghee Crock 750ml",
                quantity=1,
                unit_price_minor=119000,
                category="pantry_jars",
            ),
        ),
        courier_partner="GatiLine Courier",
        tracking_number="GTL-3003-IN",
        dispatch_pincode="682001",
        destination_pincode="390001",
        destination_city="Vadodara",
        destination_state="Gujarat",
        shipment_status="delivered",
        promised_days_ago=1,
        delivered_days_ago=1,
        scenario_tag="damage_with_photo",
    ),
    OrderSpec(
        order_number="ORD-S3-3004",
        seller_id_key="S3",
        buyer_id_key="B2",
        customer_email="rohan.kulkarni@example.org",
        order_days_ago=3,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="NLP-OIL-304",
                title="Cold-Pressed Black Sesame Oil 500ml",
                quantity=1,
                unit_price_minor=64000,
                returnable=False,
                category="perishables",
            ),
        ),
        courier_partner="Deccan Express",
        tracking_number="DEC-3004-IN",
        dispatch_pincode="682001",
        destination_pincode="411004",
        destination_city="Pune",
        destination_state="Maharashtra",
        shipment_status="delivered",
        promised_days_ago=1,
        delivered_days_ago=1,
        scenario_tag="non_returnable_item",
    ),
    OrderSpec(
        order_number="ORD-S3-3009",
        seller_id_key="S3",
        buyer_id_key="B9",
        customer_email="divya.menon@example.org",
        order_days_ago=5,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="NLP-COF-309",
                title="Chikmagalur Roast Filter Tin",
                quantity=2,
                unit_price_minor=45000,
                category="pantry_jars",
            ),
        ),
        courier_partner="Deccan Express",
        tracking_number="DEC-3009-IN",
        dispatch_pincode="682001",
        destination_pincode="682018",
        destination_city="Kochi",
        destination_state="Kerala",
        shipment_status="delivered",
        promised_days_ago=2,
        delivered_days_ago=2,
        scenario_tag="invite_pending",
    ),
    # --- S4 (Deccan Home Studio) ---
    OrderSpec(
        order_number="ORD-S4-4001",
        seller_id_key="S4",
        buyer_id_key="B6",
        customer_email="kabir.raina@example.org",
        order_days_ago=6,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="DHS-LMP-401",
                title="Brushed Brass Study Table Lamp",
                quantity=1,
                unit_price_minor=249000,
                category="home_decor",
            ),
        ),
        courier_partner="Deccan Express",
        tracking_number="DEC-4001-IN",
        dispatch_pincode="500001",
        destination_pincode="190001",
        destination_city="Srinagar",
        destination_state="Jammu & Kashmir",
        shipment_status="delivered",
        promised_days_ago=2,
        delivered_days_ago=2,
        scenario_tag="non_serviceable_pin",
    ),
    OrderSpec(
        order_number="ORD-S4-4002",
        seller_id_key="S4",
        buyer_id_key="B1",
        customer_email="ananya.sharma@example.org",
        order_days_ago=8,
        payment_method="prepaid",
        payment_status="captured",
        order_status="shipped",
        items=(
            OrderItemSpec(
                sku="DHS-SRV-402",
                title="Stoneware Matte Dinnerware Set (6-Piece)",
                quantity=1,
                unit_price_minor=185000,
                category="home_decor",
            ),
        ),
        courier_partner="SwiftParcel Logistics",
        tracking_number="SWP-4002-IN",
        dispatch_pincode="500001",
        destination_pincode="560103",
        destination_city="Bengaluru",
        destination_state="Karnataka",
        shipment_status="delayed",
        promised_days_ago=4,
        delivered_days_ago=None,
        scenario_tag="delay_proactive_credit",
    ),
    OrderSpec(
        order_number="ORD-S4-4003",
        seller_id_key="S4",
        buyer_id_key="B4",
        customer_email="vikram.joshi@example.org",
        order_days_ago=4,
        payment_method="prepaid",
        payment_status="captured",
        order_status="shipped",
        items=(
            OrderItemSpec(
                sku="DHS-VAS-403",
                title="Terracotta Ribbed Table Vase",
                quantity=1,
                unit_price_minor=129000,
                category="home_decor",
            ),
        ),
        courier_partner="Deccan Express",
        tracking_number="DEC-4003-IN",
        dispatch_pincode="500001",
        destination_pincode="302001",
        destination_city="Jaipur",
        destination_state="Rajasthan",
        shipment_status="delayed",
        promised_days_ago=1,
        delivered_days_ago=None,
        scenario_tag="delay_threshold_not_met",
    ),
    OrderSpec(
        order_number="ORD-S4-4004",
        seller_id_key="S4",
        buyer_id_key="B6",
        customer_email="kabir.raina@example.org",
        order_days_ago=8,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="DHS-CHM-404",
                title="Hand-Hammered Copper Planter Trio",
                quantity=1,
                unit_price_minor=849000,
                category="home_decor",
            ),
        ),
        courier_partner="SwiftParcel Logistics",
        tracking_number="SWP-4004-IN",
        dispatch_pincode="500001",
        destination_pincode="190001",
        destination_city="Srinagar",
        destination_state="Jammu & Kashmir",
        shipment_status="delivered",
        promised_days_ago=3,
        delivered_days_ago=3,
        scenario_tag="approval_rejected_by_seller",
    ),
    # --- S6 (Vindhya Smart Appliances) ---
    OrderSpec(
        order_number="ORD-S6-6001",
        seller_id_key="S6",
        buyer_id_key="B13",
        customer_email="nandini.rao@example.org",
        order_days_ago=6,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="VSA-ESP-601",
                title="Steel Burr Espresso Grinder Pro",
                quantity=1,
                unit_price_minor=2499000,
                category="appliances",
            ),
        ),
        courier_partner="MetroCargo Express",
        tracking_number="MTR-6001-IN",
        dispatch_pincode="380001",
        destination_pincode="400050",
        destination_city="Mumbai",
        destination_state="Maharashtra",
        shipment_status="delivered",
        promised_days_ago=2,
        delivered_days_ago=2,
        tracking_events=(
            TrackingEventSpec(
                hours_after_order=6,
                status="manifested",
                location="Ahmedabad Hub",
                description="Parcel manifested at 3.8 kg (includes dosing cup and tamper).",
            ),
            TrackingEventSpec(
                hours_after_order=42,
                status="in_transit",
                location="Surat Sorting Center",
                description="Re-weighed at transit scan: 3.1 kg reported; seal intact note.",
            ),
            TrackingEventSpec(
                hours_after_order=84,
                status="delivered",
                location="Bandra West, Mumbai",
                description="Delivered against OTP; carton weight discrepancy flagged.",
            ),
        ),
        scenario_tag="conflicting_data",
    ),
    OrderSpec(
        order_number="ORD-S6-6002",
        seller_id_key="S6",
        buyer_id_key="B4",
        customer_email="vikram.joshi@example.org",
        order_days_ago=5,
        payment_method="cod",
        payment_status="paid",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="VSA-AIR-602",
                title="Compact HEPA Desk Air Purifier",
                quantity=1,
                unit_price_minor=189000,
                category="appliances",
            ),
        ),
        courier_partner="GatiLine Courier",
        tracking_number="GTL-6002-IN",
        dispatch_pincode="380001",
        destination_pincode="302001",
        destination_city="Jaipur",
        destination_state="Rajasthan",
        shipment_status="delivered",
        promised_days_ago=2,
        delivered_days_ago=2,
        scenario_tag="cod_store_credit",
    ),
    OrderSpec(
        order_number="ORD-S6-6003",
        seller_id_key="S6",
        buyer_id_key="B5",
        customer_email="meera.iyer@example.org",
        order_days_ago=11,
        payment_method="prepaid",
        payment_status="refunded",
        order_status="returned",
        items=(
            OrderItemSpec(
                sku="VSA-KTL-603",
                title="Gooseneck Temperature Kettle 1L",
                quantity=1,
                unit_price_minor=349000,
                category="appliances",
            ),
        ),
        courier_partner="MetroCargo Express",
        tracking_number="MTR-6003-IN",
        dispatch_pincode="380001",
        destination_pincode="600018",
        destination_city="Chennai",
        destination_state="Tamil Nadu",
        shipment_status="delivered",
        promised_days_ago=8,
        delivered_days_ago=8,
        scenario_tag="historical_resolved",
    ),
    # --- S7 (Malabar Textile House) ---
    OrderSpec(
        order_number="ORD-S7-7001",
        seller_id_key="S7",
        buyer_id_key="B10",
        customer_email="sanjay.tiwari@example.org",
        order_days_ago=22,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="MTH-BED-701",
                title="300-TC Combed Cotton Queen Bedsheet",
                quantity=1,
                unit_price_minor=199000,
                category="bedding",
            ),
        ),
        courier_partner="Deccan Express",
        tracking_number="DEC-7001-IN",
        dispatch_pincode="600001",
        destination_pincode="462001",
        destination_city="Bhopal",
        destination_state="Madhya Pradesh",
        shipment_status="delivered",
        promised_days_ago=18,
        delivered_days_ago=18,
        scenario_tag="return_window_expired",
    ),
    OrderSpec(
        order_number="ORD-S7-7002",
        seller_id_key="S7",
        buyer_id_key="B3",
        customer_email="priya.verma@example.org",
        order_days_ago=4,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="MTH-TWL-702",
                title="Waffle Weave Cotton Bath Towel Set",
                quantity=1,
                unit_price_minor=159000,
                category="bedding",
            ),
        ),
        courier_partner="SwiftParcel Logistics",
        tracking_number="SWP-7002-IN",
        dispatch_pincode="600001",
        destination_pincode="226001",
        destination_city="Lucknow",
        destination_state="Uttar Pradesh",
        shipment_status="delivered",
        promised_days_ago=2,
        delivered_days_ago=2,
        scenario_tag="multilingual_hi_ready",
    ),
    # --- S8 (Konkan Spice & Tea) ---
    OrderSpec(
        order_number="ORD-S8-8001",
        seller_id_key="S8",
        buyer_id_key="B9",
        customer_email="divya.menon@example.org",
        order_days_ago=5,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="KST-INF-801",
                title="Hammered Brass Tea Infuser Pot",
                quantity=1,
                unit_price_minor=135000,
                category="teaware",
            ),
        ),
        courier_partner="SwiftParcel Logistics",
        tracking_number="SWP-8001-IN",
        dispatch_pincode="400001",
        destination_pincode="682018",
        destination_city="Kochi",
        destination_state="Kerala",
        shipment_status="delivered",
        promised_days_ago=2,
        delivered_days_ago=2,
        scenario_tag="historical_live",
    ),
    OrderSpec(
        order_number="ORD-S8-8099",
        seller_id_key="S8",
        buyer_id_key=None,  # Deliberately unlinked for order-claim flow
        customer_email="maya.deshmukh@example.org",
        order_days_ago=3,
        payment_method="prepaid",
        payment_status="captured",
        order_status="delivered",
        items=(
            OrderItemSpec(
                sku="KST-TEA-899",
                title="Estate First-Flush Tea Tin Quartet",
                quantity=1,
                unit_price_minor=142000,
                category="teaware",
            ),
        ),
        courier_partner="GatiLine Courier",
        tracking_number="GTL-8099-IN",
        dispatch_pincode="400001",
        destination_pincode="440001",
        destination_city="Nagpur",
        destination_state="Maharashtra",
        shipment_status="delivered",
        promised_days_ago=1,
        delivered_days_ago=1,
        scenario_tag="unlinked_order",
    ),
)


# ==============================================================================
# Historical + Pending Demo Cases (evaluated through real PolicyEngine when applicable)
# ==============================================================================

DEMO_CASES: tuple[HistoricalCaseSpec, ...] = (
    HistoricalCaseSpec(
        case_number="CASE-DEMO-1005",
        order_number="ORD-S1-1005",
        issue_category="return",
        customer_narrative="साड़ी का रंग मेरी पसंद के अनुसार नहीं है, कृपया रिटर्न पिकअप बुक करें।",
        status="resolved",
        decision="executed",
        days_ago=3,
        resolution_type="return_label",
        action_type="return_label",
        action_status="succeeded",
        action_ref="MOCK-LBL-DEMO-1005",
        agent_reply=(
            "ऑर्डर ORD-S1-1005 की जांच पूरी हो गई है। 14 दिन की वापसी नीति और INR 2,000 सीमा के भीतर "
            "होने के कारण INR 1,790 का रिटर्न लेबल जारी कर दिया गया है।"
        ),
        scenario_tag="historical_hi",
    ),
    HistoricalCaseSpec(
        case_number="CASE-DEMO-1004",
        order_number="ORD-S1-1004",
        issue_category="defective",
        customer_narrative="The silk border has a weaving snag near the pallu edge.",
        status="pending_approval",
        decision="needs_approval",
        days_ago=2,
        resolution_type="refund",
        action_type="refund",
        action_status="failed",
        action_ref="MOCK-FAIL-DEMO-1004",
        approval_status="pending",
        approval_reason="Payout connector timed out during verification; safe retry requires merchant confirmation.",
        agent_reply=(
            "We evaluated order ORD-S1-1004 (INR 1,650). The payout connector did not verify "
            "completion, so no funds were double-settled and the case is queued for safe retry."
        ),
        evaluate_real_policy=True,
        scenario_tag="connector_failure",
    ),
    HistoricalCaseSpec(
        case_number="CASE-DEMO-2002",
        order_number="ORD-S2-2002",
        issue_category="defective",
        customer_narrative="Left channel on the desktop DAC hums when connected over USB-C.",
        status="pending_approval",
        decision="needs_approval",
        days_ago=1,
        resolution_type="refund",
        approval_status="pending",
        approval_reason=(
            "Order value INR 4,990 exceeds Sahyadri Audio Craft auto-approval ceiling of INR 3,000."
        ),
        agent_reply=(
            "We reviewed order ORD-S2-2002. Because INR 4,990 is above the INR 3,000 automated "
            "limit, the refund request has been forwarded to Sahyadri Audio Craft for approval."
        ),
        scenario_tag="approval_approved_by_seller",
    ),
    HistoricalCaseSpec(
        case_number="CASE-DEMO-4004",
        order_number="ORD-S4-4004",
        issue_category="return",
        customer_narrative="The large copper planter is wider than our balcony ledge.",
        status="pending_approval",
        decision="needs_approval",
        days_ago=1,
        resolution_type="return_label",
        approval_status="pending",
        approval_reason=(
            "Order value INR 8,490 exceeds Deccan Home Studio auto-approval ceiling of INR 2,000."
        ),
        agent_reply=(
            "We reviewed order ORD-S4-4004. Since INR 8,490 is above the INR 2,000 automated "
            "ceiling, your return request has been escalated to Deccan Home Studio."
        ),
        scenario_tag="approval_rejected_by_seller",
    ),
    HistoricalCaseSpec(
        case_number="CASE-DEMO-2007",
        order_number="ORD-S2-2007",
        issue_category="defective",
        customer_narrative="Jack connector crackles when rotated.",
        status="resolved",
        decision="executed",
        days_ago=9,
        resolution_type="refund",
        action_type="refund",
        action_status="succeeded",
        action_ref="MOCK-REF-DEMO-8801",
        agent_reply=(
            "Order ORD-S2-2007 is resolved. A verified refund of INR 1,190 was completed under "
            "reference MOCK-REF-DEMO-8801."
        ),
        scenario_tag="historical_resolved_ref",
    ),
    HistoricalCaseSpec(
        case_number="CASE-DEMO-2008",
        order_number="ORD-S2-2008",
        issue_category="defective",
        customer_narrative="One monitor isolation pad came compressed out of the box.",
        status="investigating",
        decision=None,
        days_ago=2,
        agent_reply=(
            "We have opened case CASE-DEMO-2008 for order ORD-S2-2008 and are tracking the "
            "defective monitor isolation stand review."
        ),
        evaluate_real_policy=False,
        scenario_tag="duplicate_claim_active",
    ),
    HistoricalCaseSpec(
        case_number="CASE-DEMO-6003",
        order_number="ORD-S6-6003",
        issue_category="defective",
        customer_narrative="Kettle base thermistor does not stop boiling at target temp.",
        status="resolved",
        decision="executed",
        days_ago=6,
        resolution_type="refund",
        action_type="refund",
        action_status="succeeded",
        action_ref="MOCK-REF-DEMO-6003",
        approval_status="approved",
        approval_reason="Reviewed thermistor defect video and approved INR 3,490 refund.",
        seller_notes="Defect verified by QA bench; full refund issued.",
        agent_reply=(
            "Your defective kettle claim for ORD-S6-6003 (INR 3,490) was approved and refunded "
            "under reference MOCK-REF-DEMO-6003."
        ),
        seller_reply="Merchant Approved Exception: Defect verified by QA bench; INR 3,490 refunded.",
        scenario_tag="historical_resolved",
    ),
    # 4 prior succeeded refund cases for B12 at S2 within last 30 days
    HistoricalCaseSpec(
        case_number="CASE-DEMO-2091",
        order_number="ORD-S2-2091",
        issue_category="return",
        customer_narrative="Ear pads did not fit my studio frame.",
        status="resolved",
        decision="executed",
        days_ago=20,
        resolution_type="refund",
        action_type="refund",
        action_status="succeeded",
        action_ref="MOCK-REF-DEMO-2091",
        agent_reply="Verified refund of INR 790 completed for ORD-S2-2091.",
        scenario_tag="fraud_history_1",
    ),
    HistoricalCaseSpec(
        case_number="CASE-DEMO-2092",
        order_number="ORD-S2-2092",
        issue_category="defective",
        customer_narrative="Loose contact on stereo jack.",
        status="resolved",
        decision="executed",
        days_ago=15,
        resolution_type="refund",
        action_type="refund",
        action_status="succeeded",
        action_ref="MOCK-REF-DEMO-2092",
        agent_reply="Verified refund of INR 490 completed for ORD-S2-2092.",
        scenario_tag="fraud_history_2",
    ),
    HistoricalCaseSpec(
        case_number="CASE-DEMO-2093",
        order_number="ORD-S2-2093",
        issue_category="damaged",
        customer_narrative="Mesh frame bent during transit.",
        status="resolved",
        decision="executed",
        days_ago=10,
        resolution_type="refund",
        action_type="refund",
        action_status="succeeded",
        action_ref="MOCK-REF-DEMO-2093",
        seed_evidence_filename="demo-evidence-2093.png",
        agent_reply="Verified refund of INR 690 completed for ORD-S2-2093.",
        scenario_tag="fraud_history_3",
    ),
    HistoricalCaseSpec(
        case_number="CASE-DEMO-2094",
        order_number="ORD-S2-2094",
        issue_category="return",
        customer_narrative="Case zipper stiff on arrival.",
        status="resolved",
        decision="executed",
        days_ago=5,
        resolution_type="refund",
        action_type="refund",
        action_status="succeeded",
        action_ref="MOCK-REF-DEMO-2094",
        agent_reply="Verified refund of INR 990 completed for ORD-S2-2094.",
        scenario_tag="fraud_history_4",
    ),
)


DEMO_NOTIFICATIONS: tuple[NotificationSpec, ...] = (
    NotificationSpec(
        user_email="ananya.sharma@example.org",
        seller_key="S1",
        case_number="CASE-DEMO-1004",
        event_type="approval.requested",
        title="Payout verification retry queued",
        body="Case CASE-DEMO-1004 on order ORD-S1-1004 (INR 1,650) is awaiting safe connector retry confirmation.",
        hours_ago=6,
        read=False,
    ),
    NotificationSpec(
        user_email="meera.iyer@example.org",
        seller_key="S2",
        case_number="CASE-DEMO-2002",
        event_type="approval.requested",
        title="High-value claim awaiting merchant review",
        body="Sahyadri Audio Craft is reviewing CASE-DEMO-2002 (INR 4,990) because it exceeds the INR 3,000 auto-approval ceiling.",
        hours_ago=14,
        read=False,
    ),
    NotificationSpec(
        user_email="sahyadri.audio@example.com",
        seller_key="S2",
        case_number="CASE-DEMO-2002",
        event_type="approval.requested",
        title="Approval needed: CASE-DEMO-2002 (INR 4,990)",
        body="Meera Iyer requested a refund for Balanced USB-C Desktop DAC Amp. 1-click decision pending.",
        hours_ago=14,
        read=False,
    ),
    NotificationSpec(
        user_email="deccan.home@example.com",
        seller_key="S4",
        case_number="CASE-DEMO-4004",
        event_type="approval.requested",
        title="Approval needed: CASE-DEMO-4004 (INR 8,490)",
        body="Kabir Raina requested a return for Hand-Hammered Copper Planter Trio.",
        hours_ago=12,
        read=False,
    ),
    NotificationSpec(
        user_email="priya.verma@example.org",
        seller_key="S1",
        case_number="CASE-DEMO-1005",
        event_type="case.resolved",
        title="रिटर्न लेबल जारी किया गया",
        body="केस CASE-DEMO-1005 (ORD-S1-1005) के लिए रिटर्न लेबल सक्रिय हो गया है।",
        hours_ago=48,
        read=True,
    ),
)

DEMO_PENDING_INVITE_TOKEN = "demo-invite-nilgiri-b9"

