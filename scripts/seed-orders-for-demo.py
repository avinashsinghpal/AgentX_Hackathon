"""Seed demo orders and shipment records for the existing ABC seller, claimable by you@email.com."""
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "apps" / "api"))

os.environ.setdefault("ENV", "development")
os.environ.setdefault("SECRET_KEY", "replace-with-a-secure-random-32-byte-hex-key-in-production")

from app.db.session import get_db
from app.models.order import Order
from app.models.seller import Seller
from app.models.shipment import Shipment
from app.models.user import User

BUYER_EMAIL = "you@email.com"      # your buyer account
SELLER_STORE = "ABC"               # your seller store name

DEFAULT_SHIPPING_ADDRESS = {
    "line1": "Address on file",
    "city": "Mumbai",
    "state": "Maharashtra",
    "pincode": "400001",
}

DEMO_ORDERS = [
    {
        "order_number": "ORD-1001",
        "total_amount": 249900,  # INR 2499.00 (> INR 500 auto-approve ceiling -> needs_approval)
        "currency": "INR",
        "payment_method": "upi",
        "payment_status": "captured",
        "order_status": "delivered",
        "items": [{"name": "Wireless Earbuds", "qty": 1, "unit_price": 249900}],
        "days_ago": 5,
        "shipment": {
            "courier_partner": "Delhivery",
            "tracking_number": "DEL-ABC-1001",
            "status": "delivered",
            "promised_days_ago": 2,
            "delivered_days_ago": 1,
        },
    },
    {
        "order_number": "ORD-1002",
        "total_amount": 89900,   # INR 899.00 (delayed in transit -> delay claim test)
        "currency": "INR",
        "payment_method": "cod",
        "payment_status": "pending",
        "order_status": "shipped",
        "items": [{"name": "Phone Case", "qty": 2, "unit_price": 44950}],
        "days_ago": 6,
        "shipment": {
            "courier_partner": "BlueDart",
            "tracking_number": "BLU-ABC-1002",
            "status": "in_transit",
            "promised_days_ago": 3,
            "delivered_days_ago": None,
        },
    },
    {
        "order_number": "ORD-1003",
        "total_amount": 599900,  # INR 5999.00 (placed -> cancellation test)
        "currency": "INR",
        "payment_method": "card",
        "payment_status": "captured",
        "order_status": "placed",
        "items": [{"name": "Smartwatch", "qty": 1, "unit_price": 599900}],
        "days_ago": 1,
        "shipment": None,
    },
    {
        "order_number": "ORD-1004",
        "total_amount": 39900,   # INR 399.00 (<= INR 500 ceiling, delivered 1d ago -> auto-approved!)
        "currency": "INR",
        "payment_method": "upi",
        "payment_status": "captured",
        "order_status": "delivered",
        "items": [{"name": "USB-C Fast Cable", "qty": 1, "unit_price": 39900}],
        "days_ago": 3,
        "shipment": {
            "courier_partner": "Delhivery",
            "tracking_number": "DEL-ABC-1004",
            "status": "delivered",
            "promised_days_ago": 2,
            "delivered_days_ago": 1,
        },
    },
]


def seed() -> None:
    db = next(get_db())
    try:
        now = datetime.now(UTC)

        buyer_user = db.query(User).filter(User.email == BUYER_EMAIL).first()
        if not buyer_user:
            print(f"ERROR: Buyer user '{BUYER_EMAIL}' not found. Register first.")
            return

        seller = db.query(Seller).filter(Seller.store_name == SELLER_STORE).first()
        if not seller:
            print(f"ERROR: Seller '{SELLER_STORE}' not found.")
            return

        print(f"Seeding orders & shipments for seller '{seller.store_name}' (id={seller.id})")
        print(f"customer_email is set to '{buyer_user.email}' so you can claim them")

        created_orders = 0
        created_shipments = 0
        for o_data in DEMO_ORDERS:
            order = (
                db.query(Order)
                .filter(
                    Order.order_number == o_data["order_number"],
                    Order.seller_id == seller.id,
                )
                .first()
            )
            if order:
                print(f"  - {o_data['order_number']} already exists")
            else:
                order_date = now - timedelta(days=o_data["days_ago"])
                order = Order(
                    seller_id=seller.id,
                    buyer_id=None,  # unclaimed — buyer must link it
                    order_number=o_data["order_number"],
                    customer_email=buyer_user.email.strip().lower(),
                    order_date=order_date,
                    total_amount=o_data["total_amount"],
                    currency=o_data["currency"],
                    payment_method=o_data["payment_method"],
                    payment_status=o_data["payment_status"],
                    order_status=o_data["order_status"],
                    items=o_data["items"],
                    shipping_address=DEFAULT_SHIPPING_ADDRESS,
                )
                db.add(order)
                db.flush()
                created_orders += 1
                print(f"  + Created {o_data['order_number']} ({o_data['order_status']})")

            ship_data = o_data.get("shipment")
            if ship_data:
                existing_ship = (
                    db.query(Shipment).filter(Shipment.order_id == order.id).first()
                )
                if not existing_ship:
                    promised_at = (
                        now - timedelta(days=ship_data["promised_days_ago"])
                        if ship_data.get("promised_days_ago") is not None
                        else None
                    )
                    delivered_at = (
                        now - timedelta(days=ship_data["delivered_days_ago"])
                        if ship_data.get("delivered_days_ago") is not None
                        else None
                    )
                    db.add(
                        Shipment(
                            order_id=order.id,
                            courier_partner=ship_data["courier_partner"],
                            tracking_number=ship_data["tracking_number"],
                            dispatch_pincode="560001",
                            destination_pincode="400001",
                            promised_delivery_date=promised_at,
                            actual_delivery_date=delivered_at,
                            status=ship_data["status"],
                        )
                    )
                    created_shipments += 1
                    print(
                        f"  + Added shipment {ship_data['tracking_number']} "
                        f"({ship_data['status']}) for {o_data['order_number']}"
                    )

        db.commit()
        print(f"\nDone. Created {created_orders} order(s) and {created_shipments} shipment(s).")
        print("\nClaim any of ORD-1001, ORD-1002, ORD-1003, ORD-1004 under Merchant: ABC")

    finally:
        db.close()


if __name__ == "__main__":
    seed()
