from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session
from datetime import datetime
from uuid import UUID
from datetime import datetime, timezone
from uuid import UUID, uuid4
from models.order import Order
from models.order_item import OrderItem
from fastapi import HTTPException
from pydantic import BaseModel, Field
from fastapi import HTTPException
from database.connection import get_db
from models.conversation import Conversation
from models.message import Message
from models.profile import Profile

router = APIRouter(
    prefix="/api/conversations",
    tags=["Conversations"],
)

class StaffMessageCreate(BaseModel):
    text: str = Field(min_length=1)
    sender_id: UUID | None = None
    client_message_id: str | None = None
@router.get("/")
def get_conversations(
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    latest_message_time = (
        select(func.max(Message.created_at))
        .where(Message.conversation_id == Conversation.id)
        .correlate(Conversation)
        .scalar_subquery()
    )

    statement = (
        select(Conversation, Profile)
        .join(Profile, Profile.id == Conversation.retailer_id)
        .order_by(
            func.coalesce(
                latest_message_time,
                Conversation.updated_at,
            ).desc()
        )
        .limit(limit)
    )

    results = db.execute(statement).all()

    conversations = []

    for conversation, retailer in results:
        latest_message = db.scalar(
            select(Message)
            .where(Message.conversation_id == conversation.id)
            .order_by(
                Message.created_at.desc(),
                Message.id.desc(),
            )
            .limit(1)
        )

        conversations.append({
            "id": conversation.id,
            "retailer": {
                "id": retailer.id,
                "name": retailer.name,
                "shop_name": retailer.shop_name,
            },
            "latest_message": (
                {
                    "id": latest_message.id,
                    "kind": latest_message.kind,
                    "text": latest_message.text,
                    "transcript": latest_message.transcript,
                    "sender_id": latest_message.sender_id,
                    "created_at": latest_message.created_at,
                }
                if latest_message else None
            ),
            "updated_at": conversation.updated_at,
        })

    return conversations


@router.get("/{conversation_id}/messages")
def get_conversation_messages(
    conversation_id: UUID,
    since: datetime | None = Query(default=None),
    db: Session = Depends(get_db),
):
    # Check whether the conversation exists
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id
        )
    )

    if not conversation:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found",
        )

    # Fetch messages
    statement = select(Message).where(
        Message.conversation_id == conversation_id
    )

    # Fetch only messages created after the supplied timestamp
    if since:
        statement = statement.where(
            Message.created_at > since
        )

    statement = statement.order_by(
        Message.created_at.asc(),
        Message.id.asc(),
    )

    messages = db.scalars(statement).all()

    return [
        {
            "id": message.id,
            "conversation_id": message.conversation_id,
            "sender_id": message.sender_id,
            "kind": message.kind,
            "text": message.text,
            "transcript": message.transcript,
            "audio_key": message.audio_key,
            "draft_order_id": message.draft_order_id,
            "processing_status": message.processing_status,
            "processed_revision": message.processed_revision,
            "client_message_id": message.client_message_id,
            "created_at": message.created_at,
        }
        for message in messages
    ]


@router.post("/{conversation_id}/messages")
def create_conversation_message(
    conversation_id: UUID,
    payload: StaffMessageCreate,
    db: Session = Depends(get_db),
):
    # Check whether the conversation exists
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id
        )
    )

    if not conversation:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found",
        )

    message_text = payload.text.strip()

    if not message_text:
        raise HTTPException(
            status_code=422,
            detail="Message text cannot be empty",
        )

    # Generate an ID if the frontend did not provide one
    client_message_id = (
        payload.client_message_id or str(uuid4())
    )

    # Prevent duplicate messages when the same request is retried
    existing_message = db.scalar(
        select(Message).where(
            Message.conversation_id == conversation_id,
            Message.client_message_id == client_message_id,
        )
    )

    if existing_message:
        return {
            "id": existing_message.id,
            "conversation_id": existing_message.conversation_id,
            "sender_id": existing_message.sender_id,
            "kind": existing_message.kind,
            "text": existing_message.text,
            "client_message_id": existing_message.client_message_id,
            "created_at": existing_message.created_at,
        }

    # Create the staff reply
    message = Message(
        conversation_id=conversation_id,
        sender_id=payload.sender_id,
        kind="text",
        text=message_text,
        processing_status="pending",
        client_message_id=client_message_id,
    )

    conversation.updated_at = datetime.now(timezone.utc)

    db.add(message)
    db.commit()
    db.refresh(message)

    return {
        "id": message.id,
        "conversation_id": message.conversation_id,
        "sender_id": message.sender_id,
        "kind": message.kind,
        "text": message.text,
        "client_message_id": message.client_message_id,
        "created_at": message.created_at,
    }


@router.get("/{conversation_id}/draft")
def get_conversation_draft(
    conversation_id: UUID,
    db: Session = Depends(get_db),
):
    # Check whether the conversation exists
    conversation = db.scalar(
        select(Conversation).where(
            Conversation.id == conversation_id
        )
    )

    if not conversation:
        raise HTTPException(
            status_code=404,
            detail="Conversation not found",
        )

    # Find the latest active draft order for this conversation
    order = db.scalar(
        select(Order)
        .where(
            Order.conversation_id == conversation_id,
            Order.status.in_([
                "draft",
                "needs_clarification",
                "ready",
            ]),
        )
        .order_by(Order.created_at.desc())
        .limit(1)
    )

    if not order:
        return None

    # Fetch order items
    items = db.scalars(
        select(OrderItem).where(
            OrderItem.order_id == order.id
        )
    ).all()

    return {
        "id": order.id,
        "retailer_id": order.retailer_id,
        "conversation_id": order.conversation_id,
        "status": order.status,
        "revision": order.revision,
        "total": order.total,
        "pending_details": order.pending_details,
        "created_at": order.created_at,
        "updated_at": order.updated_at,
        "items": [
            {
                "id": item.id,
                "product_id": item.product_id,
                "quantity": item.quantity,
                "unit": item.unit,
                "base_units": item.base_units,
                "sku": item.sku_snapshot,
                "name": item.name_snapshot,
                "pack_size": item.pack_snapshot,
                "unit_price": item.unit_price,
                "line_total": item.line_total,
                "quoted_available_units": item.quoted_available_units,
            }
            for item in items
        ],
    }
