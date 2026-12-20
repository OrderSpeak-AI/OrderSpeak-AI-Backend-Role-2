
import re
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from models.conversation import Conversation
from models.order import Order
from models.order_item import OrderItem
from models.product import Product
from models.profile import Profile
from schemas.voice_order import VoiceOrderProcessRequest


class VoiceOrderService:

    @staticmethod
    def normalize(value: str | None) -> str:
        if not value:
            return ""
        return re.sub(r"[^\w]+", " ", value.casefold()).strip()

    @staticmethod
    def process_order(
        db: Session,
        request: VoiceOrderProcessRequest,
    ):
        try:
            # 1. Validate retailer.
            retailer = db.scalar(
                select(Profile).where(
                    Profile.id == request.retailer_id,
                    Profile.role == "retailer",
                )
            )

            if retailer is None:
                raise HTTPException(404, "Retailer not found")

            # 2. Validate conversation ownership.
            if request.conversation_id:
                conversation = db.scalar(
                    select(Conversation).where(
                        Conversation.id == request.conversation_id,
                        Conversation.retailer_id == retailer.id,
                    )
                )

                if conversation is None:
                    raise HTTPException(
                        404,
                        "Conversation not found for this retailer",
                    )

            # 3. Fetch actual active database products.
            products = db.scalars(
                select(Product).where(Product.active.is_(True))
            ).all()

            matched_items = []
            required_stock = {}
            order_total = Decimal("0")

            # 4. Match every extracted item against the database.
            for item in request.items:
                product_name = VoiceOrderService.normalize(
                    item.product_name
                )
                brand = VoiceOrderService.normalize(item.brand)
                pack_size = VoiceOrderService.normalize(item.pack_size)

                candidates = [
                    product
                    for product in products
                    if VoiceOrderService.normalize(product.name)
                    == product_name
                ]

                if brand:
                    candidates = [
                        product for product in candidates
                        if VoiceOrderService.normalize(product.brand)
                        == brand
                    ]

                if pack_size:
                    candidates = [
                        product for product in candidates
                        if VoiceOrderService.normalize(product.pack_size)
                        == pack_size
                    ]

                if not candidates:
                    raise HTTPException(
                        status_code=422,
                        detail={
                            "message": "Product could not be matched",
                            "product_name": item.product_name,
                            "brand": item.brand,
                            "pack_size": item.pack_size,
                        },
                    )

                if len(candidates) > 1:
                    raise HTTPException(
                        status_code=422,
                        detail={
                            "message": "Product match is ambiguous",
                            "product_name": item.product_name,
                            "matches": [
                                {
                                    "id": str(p.id),
                                    "name": p.name,
                                    "brand": p.brand,
                                    "pack_size": p.pack_size,
                                }
                                for p in candidates
                            ],
                        },
                    )

                product = candidates[0]

                # 5. Calculate quantity and price.
                if item.unit == "carton":
                    if product.wholesale_carton_price is None:
                        raise HTTPException(
                            422,
                            f"Carton price is not configured for {product.name}",
                        )

                    base_units = item.quantity * product.units_per_carton
                    unit_price = product.wholesale_carton_price
                else:
                    base_units = item.quantity
                    unit_price = product.wholesale_unit_price

                required_stock[product.id] = (
                    required_stock.get(product.id, 0) + base_units
                )

                line_total = Decimal(item.quantity) * unit_price
                order_total += line_total

                matched_items.append({
                    "product": product,
                    "quantity": item.quantity,
                    "unit": item.unit,
                    "base_units": base_units,
                    "unit_price": unit_price,
                    "line_total": line_total,
                })

            # 6. Validate combined stock requirements.
            for product_id, required_units in required_stock.items():
                product = next(
                    p for p in products if p.id == product_id
                )

                if required_units > product.available_units:
                    raise HTTPException(
                        status_code=422,
                        detail={
                            "message": "Insufficient stock",
                            "product_name": product.name,
                            "available_units": product.available_units,
                            "required_units": required_units,
                        },
                    )

            # 7. Create the draft order.
            order = Order(
                retailer_id=retailer.id,
                conversation_id=request.conversation_id,
                status="draft",
                total=order_total,
                retailer_name_snapshot=retailer.name,
            )

            db.add(order)
            db.flush()

            # 8. Add all matched order items.
            response_items = []

            for item_data in matched_items:
                product = item_data["product"]

                order_item = OrderItem(
                    order_id=order.id,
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

                db.add(order_item)

                response_items.append({
                    "product_id": product.id,
                    "product_name": product.name,
                    "brand": product.brand,
                    "pack_size": product.pack_size,
                    "quantity": item_data["quantity"],
                    "unit": item_data["unit"],
                    "unit_price": item_data["unit_price"],
                    "line_total": item_data["line_total"],
                })

            # 9. Commit everything together.
            db.commit()
            db.refresh(order)

            return {
                "order_id": order.id,
                "retailer_id": order.retailer_id,
                "conversation_id": order.conversation_id,
                "status": order.status,
                "transcript": request.transcript,
                "total": order.total,
                "items": response_items,
                "message": "Draft order created successfully. Awaiting retailer confirmation.",
            }

        except Exception:
            db.rollback()
            raise
