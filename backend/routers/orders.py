
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session
from fastapi import Query
from uuid import UUID
from database.connection import get_db
from models.order import Order
from models.profile import Profile
from schemas.order import OrderCreate, OrderResponse
from decimal import Decimal

from models.order_item import OrderItem
from models.product import Product
from schemas.order_item import OrderItemCreate, OrderItemResponse
router = APIRouter(prefix="/api/orders", tags=["Orders"])


@router.post(
    "/",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_order(
    order_data: OrderCreate,
    db: Session = Depends(get_db),
):
    retailer = db.scalar(
        select(Profile).where(
            Profile.id == order_data.retailer_id,
            Profile.role == "retailer",
        )
    )

    if retailer is None:
        raise HTTPException(
            status_code=404,
            detail="Retailer not found",
        )

    if order_data.conversation_id is not None:
        from models.conversation import Conversation

        conversation = db.scalar(
            select(Conversation).where(
                Conversation.id == order_data.conversation_id,
                Conversation.retailer_id == retailer.id,
            )
        )

        if conversation is None:
            raise HTTPException(
                status_code=404,
                detail="Conversation not found for this retailer",
            )

    new_order = Order(
        retailer_id=retailer.id,
        conversation_id=order_data.conversation_id,
        status="draft",
        total=0,
        retailer_name_snapshot=retailer.name,
    )

    try:
        db.add(new_order)
        db.commit()
        db.refresh(new_order)
    except Exception:
        db.rollback()
        raise

    return new_order

@router.get("/", response_model=list[OrderResponse])
def get_orders(
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    statement = (
        select(Order)
        .order_by(Order.created_at.desc(), Order.id)
        .offset(skip)
        .limit(limit)
    )

    return db.scalars(statement).all()

# Add this endpoint below get_orders.

@router.get("/{order_id}", response_model=OrderResponse)
def get_order(
    order_id: UUID,
    db: Session = Depends(get_db),
):
    statement = select(Order).where(Order.id == order_id)

    order = db.scalar(statement)

    if order is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    return order


@router.post(
    "/{order_id}/items",
    response_model=OrderItemResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_order_item(
    order_id: UUID,
    item_data: OrderItemCreate,
    db: Session = Depends(get_db),
):
    # Lock the order and verify that it is still a draft.
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
    )

    if order is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    if order.status != "draft":
        raise HTTPException(
            status_code=400,
            detail="Items can only be added to draft orders",
        )

    # Retrieve the active product.
    product = db.scalar(
        select(Product).where(
            Product.id == item_data.product_id,
            Product.active.is_(True),
        )
    )

    if product is None:
        raise HTTPException(
            status_code=404,
            detail="Product not found or inactive",
        )

    # Calculate base units and price.
    if item_data.unit == "carton":
        base_units = item_data.quantity * product.units_per_carton

        if product.wholesale_carton_price is None:
            raise HTTPException(
                status_code=400,
                detail="Carton price is not configured for this product",
            )

        unit_price = product.wholesale_carton_price

    else:
        base_units = item_data.quantity
        unit_price = product.wholesale_unit_price

    # Check current stock. This does not reserve stock.
    if base_units > product.available_units:
        raise HTTPException(
            status_code=400,
            detail="Insufficient available stock",
        )

    line_total = Decimal(item_data.quantity) * unit_price

    new_item = OrderItem(
        order_id=order.id,
        product_id=product.id,
        quantity=item_data.quantity,
        unit=item_data.unit,
        base_units=base_units,
        sku_snapshot=product.sku,
        name_snapshot=product.name,
        pack_snapshot=product.pack_size,
        unit_price=unit_price,
        line_total=line_total,
        product_version=product.version,
        quoted_available_units=product.available_units,
    )

    try:
        db.add(new_item)

        order.total = order.total + line_total

        db.commit()
        db.refresh(new_item)

    except Exception:
        db.rollback()
        raise

    return new_item


