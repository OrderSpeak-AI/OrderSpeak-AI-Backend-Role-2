from datetime import datetime
from uuid import UUID

from channel import Cursor, Job, enqueue
from database.connection import get_db
from fastapi import APIRouter, Depends, HTTPException, Response
from models import Conversation, Order, Profile
from models.message import Message
from pydantic import BaseModel, ConfigDict, Field
from retail import active, review
from routers.me import get_me
from shop import item_view, now, number, required, rows
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/v1", dependencies=[Depends(get_me)])


def message_view(m, c):
    state = {"pending": "received", "processed": "completed"}.get(
        m.processing_status, m.processing_status
    )
    return dict(
        id=m.id,
        conversationId=m.conversation_id,
        sender="retailer"
        if m.sender_id == c.retailer_id
        else ("staff" if m.sender_id else "assistant"),
        type=m.kind,
        text=m.text,
        transcript=m.transcript,
        audioUrl=f"/media/{m.id}"
        if m.audio_key and m.audio_key.startswith("private:")
        else None,
        audioDurationSeconds=None,
        processingStatus=state,
        createdAt=m.created_at,
        updatedAt=m.updated_at,
    )


@router.get("/conversations")
def conversations(user=Depends(get_me), db: Session = Depends(get_db)):
    result = []
    for c, p in db.execute(
        select(Conversation, Profile)
        .join(Profile, Conversation.retailer_id == Profile.id)
        .where(Profile.role == "retailer")
        .order_by(Conversation.updated_at.desc())
    ):
        messages = (
            select(Message)
            .where(Message.conversation_id == c.id)
            .order_by(Message.created_at.desc(), Message.id.desc())
        )
        last = db.scalar(messages.limit(1))
        voice = db.scalar(
            messages.where(Message.kind == "voice", Message.sender_id == p.id).limit(1)
        )
        count = (
            select(func.count())
            .select_from(Message)
            .where(Message.conversation_id == c.id, Message.sender_id == p.id)
        )
        seen = db.get(Cursor, (UUID(user["id"]), c.id))
        if seen:
            count = count.where(Message.created_at > seen.seen)
        drafts = active(db, c.id)
        o = drafts[0] if drafts else None
        a = (
            dict(
                orderId=o.id,
                orderNumber=number(o),
                itemCount=len(rows(db, o)),
                total=None if o.status == "needs_clarification" else float(o.total),
            )
            if o
            else None
        )
        result.append(
            dict(
                id=c.id,
                customerId=p.id,
                customerName=p.shop_name or p.name,
                lastMessagePreview=(last.text or last.transcript or "Voice note")[:140]
                if last
                else "",
                lastMessageAt=last.created_at if last else c.updated_at,
                unreadCount=db.scalar(count),
                activeDraftStatus=o.status if o else None,
                activeOrder=a,
                pendingQuestion=(o.pending_details or {}).get("question")
                if o
                else None,
                latestVoiceNote=dict(
                    messageId=voice.id,
                    audioUrl=message_view(voice, c)["audioUrl"],
                    durationSeconds=None,
                )
                if voice
                else None,
            )
        )
    return result


@router.get("/conversations/{cid}/draft")
def draft(cid: UUID, db: Session = Depends(get_db)):
    required(db.get(Conversation, cid))
    drafts = active(db, cid)
    if not drafts:
        return None
    o = drafts[0]
    details = o.pending_details or {}
    source = db.scalar(
        select(Message)
        .where(Message.draft_order_id == o.id, Message.sender_id == o.retailer_id)
        .order_by(Message.created_at)
        .limit(1)
    )
    requested = (source.transcript or source.text) if source else None
    items = [
        dict(
            **item_view(i),
            requestedText=requested or i.name_snapshot,
            matchStatus="matched",
            note=None,
        )
        for i in rows(db, o)
    ]
    questions = [details["question"]] if details.get("question") else []
    if len(drafts) > 1:
        questions.append("Resolve other open drafts before sending a summary.")
    return dict(
        orderId=o.id,
        orderNumber=number(o),
        status=o.status,
        revision=o.revision,
        total=None if questions else float(o.total),
        items=items,
        clarificationQuestions=questions,
        updatedAt=o.updated_at,
        canReview=bool(len(drafts) == 1 and details.get("review")),
    )


@router.get("/conversations/{cid}/messages")
def messages(cid: UUID, since: datetime | None = None, db: Session = Depends(get_db)):
    c = required(db.get(Conversation, cid))
    stmt = select(Message).where(Message.conversation_id == cid)
    if since:
        stmt = stmt.where(Message.updated_at > since)
    return [
        message_view(m, c)
        for m in db.scalars(stmt.order_by(Message.created_at, Message.id))
    ]


@router.post("/conversations/{cid}/read")
def mark(cid: UUID, user=Depends(get_me), db: Session = Depends(get_db)):
    required(db.get(Conversation, cid))
    seen = now()
    db.execute(
        insert(Cursor)
        .values(staff=UUID(user["id"]), cid=cid, seen=seen)
        .on_conflict_do_update(index_elements=["staff", "cid"], set_={"seen": seen})
    )
    db.commit()
    return None


class Reply(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=4096)
    clientId: UUID | None = None


@router.post("/conversations/{cid}/messages")
def reply(cid: UUID, body: Reply, user=Depends(get_me), db: Session = Depends(get_db)):
    c = required(db.get(Conversation, cid, with_for_update=True))
    key = f"staff:{user['id']}:{cid}:{body.clientId}" if body.clientId else None
    old = db.get(Job, key) if key else None
    if old:
        if old.contents != body.text.strip():
            raise HTTPException(409, "Reply id already used")
        return message_view(db.get(Message, old.message_id), c)
    m = enqueue(db, c, body.text.strip(), UUID(user["id"]), key=key)
    db.commit()
    return message_view(m, c)


class Review(BaseModel):
    revision: int = Field(ge=1)


@router.post("/orders/{oid}/send-summary")
def send_summary(
    oid: UUID, body: Review, user=Depends(get_me), db: Session = Depends(get_db)
):
    if user["role"] != "order_clerk":
        raise HTTPException(403, "An order clerk must review the summary")
    cid = required(db.scalar(select(Order.conversation_id).where(Order.id == oid)))
    c = required(db.get(Conversation, cid, with_for_update=True))
    opened = active(db, cid, True)
    if (
        len(opened) != 1
        or opened[0].id != oid
        or opened[0].retailer_id != c.retailer_id
        or opened[0].revision != body.revision
    ):
        raise HTTPException(409, "Refresh the draft before reviewing")
    o = opened[0]
    summary = review(db, o)
    if not summary:
        raise HTTPException(409, "Draft cannot be sent")
    m = enqueue(
        db, c, summary, UUID(user["id"]), key=f"quote:{oid}:{o.revision}", order=o
    )
    db.commit()
    return message_view(m, c)


@router.get("/media/{mid}")
def media(mid: UUID, db: Session = Depends(get_db)):
    j = required(
        db.scalar(
            select(Job).where(
                Job.message_id == mid, Job.direction == "in", Job.kind == "audio"
            )
        )
    )
    if not j.media:
        raise HTTPException(410, "Audio unavailable")
    return Response(
        j.media,
        media_type=j.mime,
        headers={
            "Cache-Control": "private, no-store",
            "X-Content-Type-Options": "nosniff",
        },
    )
