
# import uuid
# from datetime import datetime

# from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, text
# from sqlalchemy.dialects.postgresql import UUID
# from sqlalchemy.orm import Mapped, mapped_column

# from models.base import Base


# class Message(Base):
#     __tablename__ = "messages"

#     id: Mapped[uuid.UUID] = mapped_column(
#         UUID(as_uuid=True),
#         primary_key=True,
#         server_default=text("gen_random_uuid()"),
#     )

#     conversation_id: Mapped[uuid.UUID] = mapped_column(
#         UUID(as_uuid=True),
#         ForeignKey("conversations.id", ondelete="CASCADE"),
#         nullable=False,
#     )

#     sender_id: Mapped[uuid.UUID | None] = mapped_column(
#         UUID(as_uuid=True),
#         ForeignKey("profiles.id"),
#         nullable=True,
#     )

#     kind: Mapped[str] = mapped_column(
#         String,
#         nullable=False,
#     )

#     text: Mapped[str | None] = mapped_column(
#         Text,
#         nullable=True,
#     )

#     transcript: Mapped[str | None] = mapped_column(
#         Text,
#         nullable=True,
#     )

#     audio_key: Mapped[str | None] = mapped_column(
#         Text,
#         nullable=True,
#     )

#     draft_order_id: Mapped[uuid.UUID | None] = mapped_column(
#         UUID(as_uuid=True),
#         ForeignKey("orders.id"),
#         nullable=True,
#     )

#     processing_status: Mapped[str] = mapped_column(
#         String,
#         nullable=False,
#         server_default=text("'pending'"),
#     )

#     processed_revision: Mapped[int] = mapped_column(
#         Integer,
#         nullable=False,
#         server_default=text("0"),
#     )

#     client_message_id: Mapped[str] = mapped_column(
#         Text,
#         nullable=False,
#     )

#     created_at: Mapped[datetime] = mapped_column(
#         DateTime(timezone=True),
#         nullable=False,
#         server_default=text("now()"),
#     )

#     updated_at: Mapped[datetime] = mapped_column(
#         DateTime(timezone=True),
#         nullable=False,
#         server_default=text("now()"),
#     )

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, text as sql_text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from models.base import Base


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        server_default=sql_text("gen_random_uuid()"),
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )

    sender_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("profiles.id"),
        nullable=True,
    )

    kind: Mapped[str] = mapped_column(
        String,
        nullable=False,
    )

    text: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    transcript: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    audio_key: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
    )

    draft_order_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id"),
        nullable=True,
    )

    processing_status: Mapped[str] = mapped_column(
        String,
        nullable=False,
        server_default=sql_text("'pending'"),
    )

    processed_revision: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        server_default=sql_text("0"),
    )

    client_message_id: Mapped[str] = mapped_column(
        Text,
        nullable=False,
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=sql_text("now()"),
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=sql_text("now()"),
    )
