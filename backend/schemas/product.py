
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class ProductResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    sku: str
    name: str
    brand: str | None = None
    pack_size: str | None = None
    category: str | None = None
    units_per_carton: int
    retail_price: Decimal | None = None
    wholesale_unit_price: Decimal
    wholesale_carton_price: Decimal | None = None
    available_units: int
    version: int
    active: bool
    created_at: datetime
    updated_at: datetime
