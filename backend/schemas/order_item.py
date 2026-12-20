
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class OrderItemCreate(BaseModel):
    product_id: UUID
    quantity: int = Field(gt=0)
    unit: str = Field(pattern="^(unit|carton)$")


class OrderItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID
    product_id: UUID
    quantity: int
    unit: str
    base_units: int
    sku_snapshot: str | None = None
    name_snapshot: str | None = None
    pack_snapshot: str | None = None
    unit_price: Decimal
    line_total: Decimal
    product_version: int
    quoted_available_units: int | None = None
    created_at: datetime

class OrderItemUpdate(BaseModel):
    quantity: int = Field(gt=0)
    unit: str = Field(pattern="^(unit|carton)$")
