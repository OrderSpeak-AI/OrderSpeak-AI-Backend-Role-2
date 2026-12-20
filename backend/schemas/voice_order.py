
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class VoiceOrderItemInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_name: str = Field(min_length=1, max_length=255)
    brand: str | None = Field(default=None, max_length=100)
    pack_size: str | None = Field(default=None, max_length=100)
    quantity: int = Field(gt=0, le=1000)
    unit: str = Field(pattern="^(unit|carton)$")


class VoiceOrderProcessRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retailer_id: UUID
    conversation_id: UUID | None = None
    transcript: str = Field(min_length=1, max_length=5000)
    items: list[VoiceOrderItemInput] = Field(min_length=1, max_length=20)


class VoiceOrderExtractRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    retailer_id: UUID
    conversation_id: UUID | None = None
    transcript: str = Field(min_length=1, max_length=5000)

