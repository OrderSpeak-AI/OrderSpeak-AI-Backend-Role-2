
import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import Boolean, DateTime, Integer, Numeric, String, Text, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class Product(Base):
    __tablename__ = "products"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=text("gen_random_uuid()"),
    )

    sku: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    brand: Mapped[str | None] = mapped_column(String, nullable=True)
    pack_size: Mapped[str | None] = mapped_column(String, nullable=True)
    category: Mapped[str | None] = mapped_column(String, nullable=True)

    units_per_carton: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )

    retail_price: Mapped[Decimal | None] = mapped_column(
        Numeric, nullable=True
    )
    wholesale_unit_price: Mapped[Decimal] = mapped_column(
        Numeric, nullable=False
    )
    wholesale_carton_price: Mapped[Decimal | None] = mapped_column(
        Numeric, nullable=True
    )

    available_units: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("0")
    )

    version: Mapped[int] = mapped_column(
        Integer, nullable=False, server_default=text("1")
    )

    active: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("true")
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=text("now()"),
    )
