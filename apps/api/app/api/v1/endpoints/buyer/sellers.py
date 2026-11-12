from fastapi import APIRouter
from sqlalchemy import or_

from app.api.deps import DbSession, OptionalCurrentUser
from app.models.buyer import Buyer
from app.models.order import Order
from app.models.seller import Seller, SellerCustomerLink, SellerPolicy
from app.schemas.buyer import SellerPublicItem
from app.schemas.policy import normalize_parsed_rules

router = APIRouter(prefix="/sellers", tags=["Public Sellers Directory"])


@router.get("/directory", response_model=list[SellerPublicItem])
def get_sellers_directory(
    db: DbSession,
    optional_user: OptionalCurrentUser,
    q: str | None = None,
    include_onboarding: bool = False,
) -> list[SellerPublicItem]:
    if include_onboarding:
        query = db.query(Seller).filter(Seller.status.in_(["active", "onboarding"]))
    else:
        query = db.query(Seller).filter(Seller.status == "active")

    invited_seller_ids: set[str] = set()
    if optional_user is not None and optional_user.role == "buyer":
        buyer = db.query(Buyer).filter(Buyer.user_id == optional_user.id).first()
        if buyer is not None:
            links = (
                db.query(SellerCustomerLink)
                .filter(
                    SellerCustomerLink.buyer_id == buyer.id,
                    SellerCustomerLink.invite_status.in_(["pending", "accepted"]),
                )
                .all()
            )
            invited_seller_ids = {lnk.seller_id for lnk in links}

    if q and q.strip():
        search_pattern = f"%{q.strip()}%"
        query = query.filter(
            or_(
                Seller.store_name.ilike(search_pattern),
                Seller.store_url.ilike(search_pattern),
            )
        )

    sellers = query.all()
    results: list[SellerPublicItem] = []

    for s in sellers:
        # Find active policy parameters
        active_policy = (
            db.query(SellerPolicy)
            .filter(SellerPolicy.seller_id == s.id, SellerPolicy.is_active.is_(True))
            .first()
        )

        return_window = 7
        auto_approve_max = 2000.0
        shipping_fee_bearer = "seller"
        categories = ["Apparel", "Footwear", "Electronics", "Accessories"]

        if active_policy and active_policy.parsed_rules:
            policy = normalize_parsed_rules(active_policy.parsed_rules)
            if policy is not None:
                return_window = policy.returns.window_days
                shipping_fee_bearer = policy.returns.return_shipping_paid_by
                if policy.returns.eligible_categories:
                    categories = [c.capitalize() for c in policy.returns.eligible_categories]
                auto_approve_max = float(policy.refunds.auto_approve_up_to)
            else:
                # Unparseable legacy document: expose nothing but safe defaults.
                rules = active_policy.parsed_rules
                if isinstance(rules.get("returns"), dict):
                    return_window = rules["returns"].get("window_days", 7)
                    shipping_fee_bearer = rules["returns"].get(
                        "return_shipping_paid_by", "seller"
                    )

        orders_count = db.query(Order).filter(Order.seller_id == s.id).count()

        results.append(
            SellerPublicItem(
                id=s.id,
                store_name=s.store_name,
                description=f"Verified independent merchant - {s.store_url or 'Official Store'}",
                categories=categories,
                return_window_days=return_window,
                auto_approve_max_amount=auto_approve_max,
                shipping_fee_bearer=shipping_fee_bearer,
                orders_count=orders_count,
                status=s.status,
                accepting_complaints=(s.status == "active" and active_policy is not None),
                invited=(s.id in invited_seller_ids),
            )
        )

    return results
