
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class OrderCreate(BaseModel):
    retailer_id: UUID
    conversation_id: UUID | None = None


class OrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    retailer_id: UUID
    conversation_id: UUID | None = None
    status: str
    revision: int
    source_order_id: UUID | None = None
    pending_details: dict | None = None
    total: Decimal
    retailer_name_snapshot: str | None = None
    confirmed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime



