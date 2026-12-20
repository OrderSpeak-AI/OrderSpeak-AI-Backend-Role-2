
from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from database.connection import get_db
from models.order import Order
from models.product import Product
from models.profile import Profile

router = APIRouter(
    prefix="/dashboard",
    tags=["Dashboard"],
)

LOW_STOCK_THRESHOLD = 5


@router.get("/summary")
def get_dashboard_summary(db: Session = Depends(get_db)):
    total_orders = db.query(Order).count()

    draft_orders = db.query(Order).filter(
        Order.status == "draft"
    ).count()

    clarification_orders = db.query(Order).filter(
        Order.status == "needs_clarification"
    ).count()

    ready_orders = db.query(Order).filter(
        Order.status == "ready"
    ).count()

    confirmed_orders = db.query(Order).filter(
        Order.status == "confirmed"
    ).count()

    fulfilled_orders = db.query(Order).filter(
        Order.status == "fulfilled"
    ).count()

    cancelled_orders = db.query(Order).filter(
        Order.status == "cancelled"
    ).count()

    total_retailers = db.query(Profile).filter(
        Profile.role == "retailer"
    ).count()

    total_active_products = db.query(Product).filter(
        Product.active.is_(True)
    ).count()

    low_stock_products = db.query(Product).filter(
        Product.active.is_(True),
        Product.available_units > 0,
        Product.available_units <= LOW_STOCK_THRESHOLD,
    ).count()

    out_of_stock_products = db.query(Product).filter(
        Product.active.is_(True),
        Product.available_units <= 0,
    ).count()

    return {
        "orders": {
            "total": total_orders,
            "draft": draft_orders,
            "needs_clarification": clarification_orders,
            "ready": ready_orders,
            "confirmed": confirmed_orders,
            "fulfilled": fulfilled_orders,
            "cancelled": cancelled_orders,
        },
        "retailers": {
            "total": total_retailers,
        },
        "products": {
            "total_active": total_active_products,
            "low_stock": low_stock_products,
            "out_of_stock": out_of_stock_products,
            "low_stock_threshold": LOW_STOCK_THRESHOLD,
        },
    }
