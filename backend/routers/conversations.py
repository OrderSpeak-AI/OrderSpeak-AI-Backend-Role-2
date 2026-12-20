from fastapi import APIRouter, Depends, Query
from sqlalchemy import select, func
from sqlalchemy.orm import Session

from database.connection import get_db
from models.conversation import Conversation
from models.message import Message
from models.profile import Profile

router = APIRouter(
    prefix="/api/conversations",
    tags=["Conversations"],
)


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