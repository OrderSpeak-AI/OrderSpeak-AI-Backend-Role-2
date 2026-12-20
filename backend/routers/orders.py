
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
from datetime import datetime, timezone
from math import ceil

from sqlalchemy import select, func, or_, cast, String

from uuid import UUID
from schemas.order_item import (
    OrderItemCreate,
    OrderItemResponse,
    OrderItemUpdate,
)

from models.inventory_movement import InventoryMovement

from models.order_item import OrderItem

from schemas.order import OrderCreate, OrderResponse
from schemas.order_item import OrderItemCreate, OrderItemResponse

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

# @router.get("/", response_model=list[OrderResponse])
# def get_orders(
#     skip: int = Query(default=0, ge=0),
#     limit: int = Query(default=50, ge=1, le=100),
#     db: Session = Depends(get_db),
# ):
#     statement = (
#         select(Order)
#         .order_by(Order.created_at.desc(), Order.id)
#         .offset(skip)
#         .limit(limit)
#     )

#     return db.scalars(statement).all()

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



@router.post(
    "/{order_id}/confirm",
    response_model=OrderResponse,
)
def confirm_order(
    order_id: UUID,
    db: Session = Depends(get_db),
):
    try:
        # Lock the order to prevent simultaneous confirmations.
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

        # Idempotency: do not reserve stock again.
        if order.status == "confirmed":
            return order

        if order.status != "draft":
            raise HTTPException(
                status_code=400,
                detail="Only draft orders can be confirmed",
            )

        # Retrieve order items.
        items = db.scalars(
            select(OrderItem)
            .where(OrderItem.order_id == order.id)
            .order_by(OrderItem.product_id)
            .with_for_update()
        ).all()

        if not items:
            raise HTTPException(
                status_code=400,
                detail="Cannot confirm an empty order",
            )

        # Lock products in a consistent order to reduce deadlock risk.
        product_ids = sorted({item.product_id for item in items})

        products = db.scalars(
            select(Product)
            .where(Product.id.in_(product_ids))
            .order_by(Product.id)
            .with_for_update()
        ).all()

        product_map = {product.id: product for product in products}

        if len(product_map) != len(product_ids):
            raise HTTPException(
                status_code=409,
                detail="One or more products no longer exist",
            )

        required_units = {}
        price_changed = False
        stock_issues = []

        # Recheck current prices and stock.
        for item in items:
            product = product_map[item.product_id]

            if not product.active:
                raise HTTPException(
                    status_code=409,
                    detail=f"Product {product.name} is inactive",
                )

            if item.unit == "carton":
                if product.wholesale_carton_price is None:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Carton price is unavailable for {product.name}",
                    )

                current_price = product.wholesale_carton_price
            else:
                current_price = product.wholesale_unit_price

            current_line_total = Decimal(item.quantity) * current_price

            if (
                item.unit_price != current_price
                or item.product_version != product.version
            ):
                price_changed = True

            # Refresh the quoted values.
            item.unit_price = current_price
            item.line_total = current_line_total
            item.product_version = product.version
            item.quoted_available_units = product.available_units

            required_units[item.product_id] = (
                required_units.get(item.product_id, 0) + item.base_units
            )

        # Check total required stock for each product.
        for product_id, units in required_units.items():
            product = product_map[product_id]

            if units > product.available_units:
                stock_issues.append(
                    {
                        "product": product.name,
                        "required_units": units,
                        "available_units": product.available_units,
                    }
                )

        # Refresh the order total using current prices.
        order.total = sum(
            (item.line_total for item in items),
            Decimal("0"),
        )

        # Never reserve stock when the quote needs retailer approval.
        if price_changed or stock_issues:
            db.commit()

            raise HTTPException(
                status_code=409,
                detail={
                    "message": (
                        "Order details or stock availability have changed. "
                        "Please review the updated order before confirming."
                    ),
                    "price_changed": price_changed,
                    "stock_issues": stock_issues,
                    "updated_order_id": str(order.id),
                    "updated_total": str(order.total),
                },
            )

        # Reserve stock and record inventory movements.
        for product_id, units in required_units.items():
            product = product_map[product_id]

            product.available_units -= units
            product.version += 1
            product.updated_at = datetime.now(timezone.utc)

            movement = InventoryMovement(
                order_id=order.id,
                product_id=product.id,
                kind="reserve",
                units=units,
            )
            db.add(movement)

        order.status = "confirmed"
        order.confirmed_at = datetime.now(timezone.utc)
        order.updated_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(order)

        return order

    except HTTPException:
        raise

    except Exception:
        db.rollback()
        raise

@router.post(
    "/{order_id}/cancel",
    response_model=OrderResponse,
)
def cancel_order(
    order_id: UUID,
    db: Session = Depends(get_db),
):
    try:
        # Lock the order to prevent simultaneous confirmation/cancellation.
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

        # Idempotency: already cancelled orders need no further action.
        if order.status == "cancelled":
            return order

        if order.status == "fulfilled":
            raise HTTPException(
                status_code=400,
                detail="Fulfilled orders cannot be cancelled",
            )

        if order.status not in ("draft", "confirmed"):
            raise HTTPException(
                status_code=400,
                detail=f"Orders with status '{order.status}' cannot be cancelled",
            )

        # Draft orders have not reserved stock.
        if order.status == "confirmed":
            movements = db.scalars(
                select(InventoryMovement)
                .where(InventoryMovement.order_id == order.id)
            ).all()

            # Calculate the net reserved quantity for each product.
            reserved_units = {}

            for movement in movements:
                if movement.kind == "reserve":
                    reserved_units[movement.product_id] = (
                        reserved_units.get(movement.product_id, 0)
                        + movement.units
                    )
                elif movement.kind == "release":
                    reserved_units[movement.product_id] = (
                        reserved_units.get(movement.product_id, 0)
                        - movement.units
                    )

            # Only release quantities that are still reserved.
            remaining_reservations = {
                product_id: units
                for product_id, units in reserved_units.items()
                if units > 0
            }

            product_ids = sorted(remaining_reservations)

            if product_ids:
                products = db.scalars(
                    select(Product)
                    .where(Product.id.in_(product_ids))
                    .order_by(Product.id)
                    .with_for_update()
                ).all()

                product_map = {
                    product.id: product for product in products
                }

                if len(product_map) != len(product_ids):
                    raise HTTPException(
                        status_code=409,
                        detail="A reserved product could not be found",
                    )

                for product_id, units in remaining_reservations.items():
                    product = product_map[product_id]

                    product.available_units += units
                    product.version += 1
                    product.updated_at = datetime.now(timezone.utc)

                    db.add(
                        InventoryMovement(
                            order_id=order.id,
                            product_id=product_id,
                            kind="release",
                            units=units,
                        )
                    )

        order.status = "cancelled"
        order.updated_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(order)

        return order

    except HTTPException:
        raise

    except Exception:
        db.rollback()
        raise


@router.post("/{order_id}/fulfil")
def fulfil_order(
    order_id: UUID,
    db: Session = Depends(get_db),
):
    order = db.scalar(
        select(Order)
        .where(Order.id == order_id)
        .with_for_update()
    )

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    if order.status == "fulfilled":
        return {
            "message": "Order is already fulfilled",
            "order_id": order.id,
            "status": order.status,
        }

    if order.status != "confirmed":
        raise HTTPException(
            status_code=400,
            detail="Only confirmed orders can be fulfilled",
        )

    order.status = "fulfilled"

    db.commit()
    db.refresh(order)

    return {
        "message": "Order fulfilled successfully",
        "order_id": order.id,
        "status": order.status,
    }


@router.get("/{order_id}/invoice")
def get_order_invoice(
    order_id: UUID,
    db: Session = Depends(get_db),
):
    # Find the order
    order = db.scalar(
        select(Order).where(Order.id == order_id)
    )

    if not order:
        raise HTTPException(
            status_code=404,
            detail="Order not found",
        )

    # Invoices are available only for confirmed or fulfilled orders
    if order.status not in ["confirmed", "fulfilled"]:
        raise HTTPException(
            status_code=400,
            detail="Invoice is only available for confirmed or fulfilled orders",
        )

    # Fetch order items
    items = db.scalars(
        select(OrderItem).where(
            OrderItem.order_id == order.id
        )
    ).all()

    return {
        "invoice": {
            "order_id": order.id,
            "retailer_id": order.retailer_id,
            "retailer_name": order.retailer_name_snapshot,
            "order_date": order.created_at,
            "confirmed_at": order.confirmed_at,
            "status": order.status,
            "total": order.total,
        },
        "items": [
            {
                "product_id": item.product_id,
                "sku": item.sku_snapshot,
                "product_name": item.name_snapshot,
                "pack_size": item.pack_snapshot,
                "quantity": item.quantity,
                "unit": item.unit,
                "unit_price": item.unit_price,
                "line_total": item.line_total,
            }
            for item in items
        ],
    }


@router.patch(
    "/{order_id}/items/{item_id}",
    response_model=OrderItemResponse,
)
def update_order_item(
    order_id: UUID,
    item_id: UUID,
    item_data: OrderItemUpdate,
    db: Session = Depends(get_db),
):
    try:
        order = db.scalar(
            select(Order)
            .where(Order.id == order_id)
            .with_for_update()
        )

        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")

        if order.status != "draft":
            raise HTTPException(
                status_code=400,
                detail="Only draft order items can be updated",
            )

        item = db.scalar(
            select(OrderItem)
            .where(
                OrderItem.id == item_id,
                OrderItem.order_id == order.id,
            )
            .with_for_update()
        )

        if item is None:
            raise HTTPException(status_code=404, detail="Order item not found")

        product = db.scalar(
            select(Product)
            .where(Product.id == item.product_id)
            .with_for_update()
        )

        if product is None or not product.active:
            raise HTTPException(
                status_code=404,
                detail="Product not found or inactive",
            )

        if item_data.unit == "carton":
            if product.wholesale_carton_price is None:
                raise HTTPException(
                    status_code=400,
                    detail="Carton price is not configured for this product",
                )

            base_units = item_data.quantity * product.units_per_carton
            unit_price = product.wholesale_carton_price
        else:
            base_units = item_data.quantity
            unit_price = product.wholesale_unit_price

        # Include other items of the same product in the stock check.
        other_items = db.scalars(
            select(OrderItem).where(
                OrderItem.order_id == order.id,
                OrderItem.product_id == product.id,
                OrderItem.id != item.id,
            )
        ).all()

        total_required_units = base_units + sum(
            other.base_units for other in other_items
        )

        if total_required_units > product.available_units:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Insufficient available stock",
                    "required_units": total_required_units,
                    "available_units": product.available_units,
                },
            )

        item.quantity = item_data.quantity
        item.unit = item_data.unit
        item.base_units = base_units
        item.unit_price = unit_price
        item.line_total = Decimal(item_data.quantity) * unit_price
        item.product_version = product.version
        item.quoted_available_units = product.available_units

        db.flush()

        # Recalculate total from all order items.
        all_items = db.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id)
        ).all()

        order.total = sum(
            (order_item.line_total for order_item in all_items),
            Decimal("0"),
        )
        order.updated_at = datetime.now(timezone.utc)

        db.commit()
        db.refresh(item)

        return item

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise


@router.delete(
    "/{order_id}/items/{item_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_order_item(
    order_id: UUID,
    item_id: UUID,
    db: Session = Depends(get_db),
):
    try:
        order = db.scalar(
            select(Order)
            .where(Order.id == order_id)
            .with_for_update()
        )

        if order is None:
            raise HTTPException(status_code=404, detail="Order not found")

        if order.status != "draft":
            raise HTTPException(
                status_code=400,
                detail="Only draft order items can be deleted",
            )

        item = db.scalar(
            select(OrderItem)
            .where(
                OrderItem.id == item_id,
                OrderItem.order_id == order.id,
            )
            .with_for_update()
        )

        if item is None:
            raise HTTPException(status_code=404, detail="Order item not found")

        db.delete(item)
        db.flush()

        remaining_items = db.scalars(
            select(OrderItem).where(OrderItem.order_id == order.id)
        ).all()

        order.total = sum(
            (remaining_item.line_total for remaining_item in remaining_items),
            Decimal("0"),
        )
        order.updated_at = datetime.now(timezone.utc)

        db.commit()

        return None

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise


@router.post(
    "/{order_id}/repeat",
    response_model=OrderResponse,
    status_code=status.HTTP_201_CREATED,
)
def repeat_order(
    order_id: UUID,
    db: Session = Depends(get_db),
):
    try:
        # Lock the original order.
        source_order = db.scalar(
            select(Order)
            .where(Order.id == order_id)
            .with_for_update()
        )

        if source_order is None:
            raise HTTPException(
                status_code=404,
                detail="Original order not found",
            )

        if source_order.status not in ("confirmed", "fulfilled"):
            raise HTTPException(
                status_code=400,
                detail="Only confirmed or fulfilled orders can be repeated",
            )

        # Retrieve original order items.
        source_items = db.scalars(
            select(OrderItem)
            .where(OrderItem.order_id == source_order.id)
            .order_by(OrderItem.product_id)
        ).all()

        if not source_items:
            raise HTTPException(
                status_code=400,
                detail="Original order has no items",
            )

        product_ids = sorted({
            item.product_id for item in source_items
        })

        # Lock current products.
        products = db.scalars(
            select(Product)
            .where(Product.id.in_(product_ids))
            .order_by(Product.id)
            .with_for_update()
        ).all()

        product_map = {
            product.id: product for product in products
        }

        if len(product_map) != len(product_ids):
            raise HTTPException(
                status_code=409,
                detail="One or more original products no longer exist",
            )

        required_units = {}
        new_items_data = []
        new_total = Decimal("0")

        # Recalculate using current product prices and carton sizes.
        for old_item in source_items:
            product = product_map[old_item.product_id]

            if not product.active:
                raise HTTPException(
                    status_code=409,
                    detail=f"Product {product.name} is inactive",
                )

            if old_item.unit == "carton":
                if product.wholesale_carton_price is None:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Carton price unavailable for {product.name}",
                    )

                base_units = (
                    old_item.quantity * product.units_per_carton
                )
                unit_price = product.wholesale_carton_price

            else:
                base_units = old_item.quantity
                unit_price = product.wholesale_unit_price

            line_total = Decimal(old_item.quantity) * unit_price

            required_units[product.id] = (
                required_units.get(product.id, 0) + base_units
            )

            new_items_data.append({
                "product": product,
                "quantity": old_item.quantity,
                "unit": old_item.unit,
                "base_units": base_units,
                "unit_price": unit_price,
                "line_total": line_total,
            })

            new_total += line_total

        # Check the total required stock for each product.
        stock_issues = []

        for product_id, required in required_units.items():
            product = product_map[product_id]

            if required > product.available_units:
                stock_issues.append({
                    "product": product.name,
                    "required_units": required,
                    "available_units": product.available_units,
                })

        if stock_issues:
            raise HTTPException(
                status_code=409,
                detail={
                    "message": "Insufficient stock to repeat this order",
                    "stock_issues": stock_issues,
                },
            )

        # Create a new draft order.
        new_order = Order(
            retailer_id=source_order.retailer_id,
            conversation_id=source_order.conversation_id,
            source_order_id=source_order.id,
            status="draft",
            revision=1,
            total=new_total,
            retailer_name_snapshot=source_order.retailer_name_snapshot,
        )

        db.add(new_order)
        db.flush()

        # Copy items with current prices and product information.
        for item_data in new_items_data:
            product = item_data["product"]

            new_item = OrderItem(
                order_id=new_order.id,
                product_id=product.id,
                quantity=item_data["quantity"],
                unit=item_data["unit"],
                base_units=item_data["base_units"],
                sku_snapshot=product.sku,
                name_snapshot=product.name,
                pack_snapshot=product.pack_size,
                unit_price=item_data["unit_price"],
                line_total=item_data["line_total"],
                product_version=product.version,
                quoted_available_units=product.available_units,
            )

            db.add(new_item)

        db.commit()
        db.refresh(new_order)

        return new_order

    except HTTPException:
        db.rollback()
        raise

    except Exception:
        db.rollback()
        raise


# @router.get("/", response_model=list[OrderResponse])
# def get_orders(
#     retailer_id: UUID | None = Query(default=None),
#     order_status: str | None = Query(
#         default=None,
#         alias="status",
#         pattern="^(draft|needs_clarification|ready|confirmed|fulfilled|cancelled)$",
#     ),
#     skip: int = Query(default=0, ge=0),
#     limit: int = Query(default=50, ge=1, le=100),
#     db: Session = Depends(get_db),
# ):
#     statement = select(Order)

#     if retailer_id is not None:
#         statement = statement.where(
#             Order.retailer_id == retailer_id
#         )

#     if order_status is not None:
#         statement = statement.where(
#             Order.status == order_status
#         )

#     statement = (
#         statement
#         .order_by(Order.created_at.desc(), Order.id)
#         .offset(skip)
#         .limit(limit)
#     )

#     return db.scalars(statement).all()

@router.get("/")
def get_orders(
    status: str | None = None,
    search: str | None = None,
    customer_id: UUID | None = Query(default=None, alias="customerId"),
    # customer_id: uuid.UUID | None = Query(default=None, alias="customerId"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100, alias="pageSize"),
    db: Session = Depends(get_db),
):
    # Join orders with retailers
    statement = (
        select(Order)
        .join(Profile, Profile.id == Order.retailer_id)
    )

    count_statement = (
        select(func.count(Order.id))
        .select_from(Order)
        .join(Profile, Profile.id == Order.retailer_id)
    )

    filters = []

    # Filter by order status
    if status:
        filters.append(Order.status == status)

    # Filter by retailer/customer ID
    if customer_id:
        filters.append(Order.retailer_id == customer_id)

    # Search by order ID, retailer name, or shop name
    if search:
        search_term = f"%{search.strip()}%"

        filters.append(
            or_(
                cast(Order.id, String).ilike(search_term),
                Order.retailer_name_snapshot.ilike(search_term),
                Profile.name.ilike(search_term),
                Profile.shop_name.ilike(search_term),
            )
        )

    if filters:
        statement = statement.where(*filters)
        count_statement = count_statement.where(*filters)

    # Total matching orders
    total = db.scalar(count_statement) or 0

    # Pagination
    orders = db.scalars(
        statement
        .order_by(Order.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": ceil(total / page_size) if total else 0,
        "items": [
            {
                "id": order.id,
                "retailer_id": order.retailer_id,
                "conversation_id": order.conversation_id,
                "status": order.status,
                "revision": order.revision,
                "total": order.total,
                "retailer_name": order.retailer_name_snapshot,
                "created_at": order.created_at,
                "updated_at": order.updated_at,
                "confirmed_at": order.confirmed_at,
            }
            for order in orders
        ],
    }
