"""Signed WhatsApp ingress, private durable jobs, and one-at-a-time delivery."""

import hashlib
import hmac
import json
import logging
import os
import re
import threading
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

import httpx
from database.connection import get_db, get_session_factory
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import PlainTextResponse
from groq import Groq
from models import Conversation, Order, Profile
from models.message import Message
from retail import receive
from shop import invoice_pdf, now, number
from sqlalchemy import (
    Column,
    DateTime,
    Integer,
    LargeBinary,
    String,
    Uuid,
    select,
    text,
    update,
)
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import DeclarativeBase, Session, deferred

log = logging.getLogger("orderspeak")
router = APIRouter()
MAX = 10 * 1024 * 1024
MIMES = {
    "audio/ogg": "ogg",
    "audio/mpeg": "mp3",
    "audio/wav": "wav",
    "audio/mp4": "m4a",
    "audio/aac": "aac",
    "audio/webm": "webm",
    "audio/flac": "flac",
    "audio/amr": "amr",
}


class Private(DeclarativeBase):
    pass


class Job(Private):
    __tablename__ = "channel_jobs"
    __table_args__ = {"schema": "orderspeak_private"}
    key = Column(String, primary_key=True)
    cid = Column(Uuid, index=True, nullable=False)
    direction = Column(String, nullable=False)
    source = Column(String, nullable=False)
    contents = Column(String, nullable=False)
    kind = Column(String, nullable=False)
    message_id = Column(Uuid, unique=True)
    order_id = Column(Uuid)
    external = Column(String, unique=True)
    state = Column(String, nullable=False, default="queued", index=True)
    attempts = Column(Integer, nullable=False, default=0)
    due = Column(DateTime(timezone=True), nullable=False, default=now)
    created = Column(DateTime(timezone=True), nullable=False, default=now)
    event_time = Column(DateTime(timezone=True), nullable=False, default=now)
    media = deferred(Column(LargeBinary))
    mime = Column(String)


class Cursor(Private):
    __tablename__ = "read_markers"
    __table_args__ = {"schema": "orderspeak_private"}
    staff = Column(Uuid, primary_key=True)
    cid = Column(Uuid, primary_key=True)
    seen = Column(DateTime(timezone=True), nullable=False)


def setting(name):
    value = os.getenv(name, "").strip()
    if not value:
        raise HTTPException(503, "Messaging is not configured")
    return value


def mappings():
    result = {}
    for phone, m in json.loads(setting("WHATSAPP_RETAILER_CONTEXTS_JSON")).items():
        phone = phone.removeprefix("+")
        pair = (uuid.UUID(m["retailer_id"]), uuid.UUID(m["conversation_id"]))
        if (
            not re.fullmatch(r"[1-9][0-9]{6,14}", phone)
            or phone in result
            or any(pair[0] == p[0] or pair[1] == p[1] for p in result.values())
        ):
            raise ValueError("Ambiguous WhatsApp mapping")
        result[phone] = pair
    return result


def destination(db, c):
    profile = db.get(Profile, c.retailer_id)
    if profile and profile.role == "retailer":
        for phone, identity in mappings().items():
            if identity == (c.retailer_id, c.id):
                return phone
    raise HTTPException(409, "Missing or invalid retailer mapping")


def enabled():
    return os.getenv("WHATSAPP_ENABLED") == "true"


def validate_settings():
    if not enabled():
        raise HTTPException(503, "WhatsApp delivery is disabled")
    for key in (
        "WHATSAPP_ACCESS_TOKEN",
        "WHATSAPP_PHONE_NUMBER_ID",
        "WHATSAPP_APP_SECRET",
        "WHATSAPP_VERIFY_TOKEN",
        "WHATSAPP_BUSINESS_ACCOUNT_ID",
        "GROQ_API_KEY",
    ):
        setting(key)
    if (
        not re.fullmatch(r"v\d+\.\d+", setting("WHATSAPP_GRAPH_API_VERSION"))
        or not mappings()
    ):
        raise ValueError("Invalid Graph settings")


def in_window(db, cid):
    return (
        db.scalar(
            select(Job.key)
            .where(
                Job.cid == cid,
                Job.direction == "in",
                Job.event_time > now() - timedelta(hours=24),
            )
            .limit(1)
        )
        is not None
    )


@router.get("/webhook", response_class=PlainTextResponse)
def verify(request: Request):
    p = request.query_params
    if (
        not enabled()
        or p.get("hub.mode") != "subscribe"
        or not hmac.compare_digest(
            p.get("hub.verify_token", "").encode(),
            setting("WHATSAPP_VERIFY_TOKEN").encode(),
        )
        or not p.get("hub.challenge")
    ):
        raise HTTPException(403, "Verification failed")
    return p["hub.challenge"]


def ingest(db, payload):
    phones = mappings()
    if payload.get("object") != "whatsapp_business_account":
        return
    for entry in payload.get("entry", []):
        if str(entry.get("id")) != setting("WHATSAPP_BUSINESS_ACCOUNT_ID"):
            continue
        for change in entry.get("changes", []):
            value = change.get("value", {})
            if change.get("field") != "messages" or str(
                value.get("metadata", {}).get("phone_number_id")
            ) != setting("WHATSAPP_PHONE_NUMBER_ID"):
                continue
            for report in value.get("statuses", []):
                status = report.get("status")
                if status not in (
                    "sent",
                    "delivered",
                    "read",
                    "failed",
                ) or not report.get("id"):
                    continue
                job = db.scalar(
                    select(Job)
                    .where(Job.direction == "out", Job.external == report["id"])
                    .with_for_update()
                )
                if (
                    job
                    and job.state not in ("failed", "read")
                    and (status != "sent" or job.state != "delivered")
                ):
                    job.state = status
                    if status == "failed" and job.message_id:
                        invalidate_unsent_quote(db, job)
                        m = db.get(Message, job.message_id)
                        m.processing_status = "failed"
                        m.updated_at = now()
                    db.flush()
            for msg in value.get("messages", []):
                phone = msg.get("from")
                if phone not in phones or not msg.get("id"):
                    continue
                rid, cid = phones[phone]
                c = db.get(Conversation, cid)
                if (
                    not c
                    or c.retailer_id != rid
                    or db.get(Profile, rid).role != "retailer"
                ):
                    continue
                kind = msg.get("type")
                if kind not in ("text", "audio"):
                    continue
                value_text = msg[kind]["body" if kind == "text" else "id"]
                if not isinstance(value_text, str) or not 1 <= len(value_text) <= 5000:
                    continue
                event = datetime.fromtimestamp(int(msg["timestamp"]), tz=timezone.utc)
                if event > now() + timedelta(minutes=5) or event < now() - timedelta(
                    hours=24
                ):
                    continue
                db.execute(
                    insert(Job)
                    .values(
                        key="in:" + msg["id"],
                        cid=cid,
                        direction="in",
                        source=phone,
                        kind=kind,
                        contents=value_text,
                        external=msg["id"],
                        event_time=event,
                    )
                    .on_conflict_do_nothing()
                )
    db.commit()


@router.post("/webhook")
async def webhook(request: Request, db: Session = Depends(get_db)):
    from starlette.concurrency import run_in_threadpool

    if not enabled():
        raise HTTPException(503, "WhatsApp is disabled")
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > 1048576:
            raise HTTPException(413, "Payload too large")
        raw.extend(chunk)
    expected = (
        "sha256="
        + hmac.new(
            setting("WHATSAPP_APP_SECRET").encode(), raw, hashlib.sha256
        ).hexdigest()
    )
    if not hmac.compare_digest(
        expected.encode(), request.headers.get("x-hub-signature-256", "").encode()
    ):
        raise HTTPException(403, "Invalid signature")
    try:
        await run_in_threadpool(ingest, db, json.loads(raw))
    except (ValueError, KeyError, AttributeError, OverflowError, TypeError):
        raise HTTPException(400, "Invalid webhook")
    return {"ok": True}


def graph(endpoint):
    return (
        "https://graph.facebook.com/"
        + setting("WHATSAPP_GRAPH_API_VERSION")
        + "/"
        + endpoint
    )


def headers():
    return {"Authorization": "Bearer " + setting("WHATSAPP_ACCESS_TOKEN")}


def download(media_id):
    if not re.fullmatch("[0-9]+", media_id):
        raise ValueError("Invalid media")
    with httpx.Client(headers=headers(), timeout=20, follow_redirects=False) as client:
        meta = (
            client.get(
                graph(media_id),
                params={"phone_number_id": setting("WHATSAPP_PHONE_NUMBER_ID")},
            )
            .raise_for_status()
            .json()
        )
        url = urlsplit(meta["url"])
        if (
            url.scheme != "https"
            or url.hostname != "lookaside.fbsbx.com"
            or url.username
            or url.password
            or url.port not in (None, 443)
        ):
            raise ValueError("Untrusted media location")
        if int(meta.get("file_size", 0)) > MAX:
            raise ValueError("Audio exceeds size limit")
        data = bytearray()
        with client.stream("GET", meta["url"]) as r:
            r.raise_for_status()
            mime = r.headers.get("content-type", "").split(";")[0].strip().lower()
            if mime not in MIMES:
                raise ValueError("Invalid media type")
            for chunk in r.iter_bytes(65536):
                if len(data) + len(chunk) > MAX:
                    raise ValueError("Audio exceeds size limit")
                data.extend(chunk)
        if not data:
            raise ValueError("Empty audio")
        return bytes(data), mime


def transcribe(blob, mime):
    result = Groq(
        api_key=setting("GROQ_API_KEY"), timeout=40, max_retries=0
    ).audio.transcriptions.create(
        file=("order." + MIMES[mime], blob, mime),
        model=os.getenv("GROQ_VOICE_MODEL", "whisper-large-v3-turbo"),
        response_format="verbose_json",
        temperature=0,
    )
    text = result.text.strip()
    if not 1 <= len(text) <= 5000:
        raise ValueError("Missing or oversized transcript")
    return text


def enqueue(db, c, body, staff=None, key=None, order=None, document=False):
    if not enabled() or not in_window(db, c.id):
        raise HTTPException(409, "No open WhatsApp service window")
    if not body.strip() or len(body) > 4096:
        raise HTTPException(422, "Reply must be 1 to 4096 characters")
    phone = destination(db, c)
    mid = uuid.uuid4()
    message = Message(
        id=mid,
        conversation_id=c.id,
        sender_id=staff,
        kind="text",
        text=body,
        client_message_id=str(mid),
        processing_status="pending",
        draft_order_id=order.id if order else None,
        created_at=now(),
        updated_at=now(),
    )
    db.add(message)
    db.add(
        Job(
            key=key or "out:" + str(mid),
            cid=c.id,
            source=phone,
            direction="out",
            contents=body,
            kind="document" if document else "text",
            order_id=order.id if order else None,
            message_id=mid,
        )
    )
    c.updated_at = now()
    return message


def process(db, job):
    c = db.get(Conversation, job.cid, with_for_update=True)
    if destination(db, c) != job.source:
        raise ValueError("Mapping changed")
    voice = job.kind == "audio"
    if voice:
        job.media, job.mime = download(job.contents)
        body = transcribe(job.media, job.mime)
    else:
        body = job.contents
    job.message_id = uuid.uuid4()
    msg = Message(
        id=job.message_id,
        conversation_id=c.id,
        sender_id=c.retailer_id,
        kind="voice" if voice else "text",
        text=None if voice else body,
        transcript=body if voice else None,
        audio_key="private:" + str(job.message_id) if voice else None,
        client_message_id=str(job.message_id),
        processing_status="completed",
        created_at=now(),
        updated_at=now(),
    )
    db.add(msg)
    # Voice is accepted for ordering. Approval has to be typed and refer to a
    # summary which the provider accepted for this conversation.
    cmd = re.fullmatch(
        r"(confirm|تصدیق)\s+(os-[a-f0-9]{12}-[0-9]+)", body.strip().casefold()
    )
    if cmd:
        from retail import active, reference

        opened = active(db, c.id, True)
        matched = next((o for o in opened if reference(o).casefold() == cmd[2]), None)
        sent = (
            db.get(Job, f"quote:{matched.id}:{matched.revision}") if matched else None
        )
        if (
            voice
            or not sent
            or sent.state not in ("sent", "delivered", "read")
            or sent.source != job.source
            or sent.cid != c.id
        ):
            order, reply = (
                None,
                "Please type the full confirmation code after receiving your latest summary.",
            )
        else:
            order, reply = receive(db, c.id, body)
    else:
        order, reply = receive(db, c.id, body)
    if order:
        msg.draft_order_id = order.id
    if reply:
        enqueue(db, c, reply, key="reply:" + job.key, order=order)
    if order and order.status == "confirmed":
        enqueue(
            db,
            c,
            "Invoice " + number(order),
            key="pdf:" + job.key,
            order=order,
            document=True,
        )
    job.state = "completed"
    c.updated_at = now()


def deliver(db, j):
    c = db.get(Conversation, j.cid)
    if destination(db, c) != j.source or not in_window(db, c.id):
        raise ValueError("Invalid destination or window")
    if j.key.startswith("quote:"):
        order = db.get(Order, j.order_id)
        if (
            not order
            or order.status != "ready"
            or order.retailer_id != c.retailer_id
            or j.key != f"quote:{order.id}:{order.revision}"
        ):
            raise ValueError("Superseded summary")
    base = setting("WHATSAPP_PHONE_NUMBER_ID")
    payload = {"messaging_product": "whatsapp", "to": j.source, "type": j.kind}
    with httpx.Client(headers=headers(), timeout=20, follow_redirects=False) as client:
        if j.kind == "document":
            order = db.get(Order, j.order_id)
            if order.retailer_id != c.retailer_id:
                raise ValueError("Owner mismatch")
            filename = number(order) + ".pdf"
            upload = (
                client.post(
                    graph(base + "/media"),
                    data={"messaging_product": "whatsapp", "type": "application/pdf"},
                    files={
                        "file": (filename, invoice_pdf(db, order), "application/pdf")
                    },
                )
                .raise_for_status()
                .json()
            )
            payload["document"] = {"id": upload["id"], "filename": filename}
        else:
            payload["text"] = {"body": j.contents}
        result = (
            client.post(graph(base + "/messages"), json=payload)
            .raise_for_status()
            .json()
        )
        return result["messages"][0]["id"]


def invalidate_unsent_quote(db, j):
    if j.key.startswith("quote:") and j.order_id:
        o = db.get(Order, j.order_id, with_for_update=True)
        if o and o.status == "ready" and j.key == f"quote:{o.id}:{o.revision}":
            o.status = "draft"
            o.revision += 1
            o.pending_details = {"review": True}
            o.updated_at = now()


def tick(factory):
    """One durable job. Never retry an uncertain external send automatically."""
    with factory() as db:
        if not db.scalar(text("select pg_try_advisory_xact_lock(9413782)")):
            return False
        from sqlalchemy.orm import aliased

        earlier = aliased(Job)
        blocked = (
            select(earlier.key)
            .where(
                earlier.cid == Job.cid,
                earlier.created < Job.created,
                earlier.state.in_(("queued", "sending")),
            )
            .exists()
        )
        j = db.scalar(
            select(Job)
            .where(Job.state == "queued", Job.due <= now(), ~blocked)
            .order_by(Job.created, Job.key)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if j is None:
            return False
        key = j.key
        outbound = j.direction == "out"
        try:
            if outbound:
                j.state = "sending"
                j.due = now() + timedelta(minutes=4)
                db.commit()
                external = deliver(db, j)
                j.external = external
                j.state = "sent"
                message = db.get(Message, j.message_id)
                message.processing_status = "completed"
                message.updated_at = now()
            else:
                process(db, j)
            db.commit()
        except Exception as err:
            db.rollback()
            log.warning("Channel job failed (%s)", type(err).__name__)
            j = db.get(Job, key, with_for_update=True)
            if j.state not in ("queued", "sending"):
                return True
            j.attempts += 1
            if not outbound and j.attempts < 3:
                j.due = now() + timedelta(seconds=10 * j.attempts)
            else:
                j.state = "failed"
                if outbound:
                    invalidate_unsent_quote(db, j)
                    m = db.get(Message, j.message_id)
                    m.processing_status = "failed"
                    m.updated_at = now()
                else:
                    c = db.get(Conversation, j.cid)
                    j.message_id = uuid.uuid4()
                    db.add(
                        Message(
                            id=j.message_id,
                            conversation_id=j.cid,
                            sender_id=c.retailer_id,
                            kind="voice" if j.kind == "audio" else "text",
                            text=j.contents if j.kind == "text" else None,
                            client_message_id=str(j.message_id),
                            processing_status="failed",
                        )
                    )
            db.commit()
        return True


def sweep(factory):
    with factory.begin() as db:
        db.execute(
            update(Job)
            .where(Job.created < now() - timedelta(days=7), Job.media.is_not(None))
            .values(media=None, mime=None)
        )
        for job in db.scalars(
            select(Job)
            .where(Job.state == "sending", Job.due < now())
            .with_for_update(skip_locked=True)
        ):
            job.state = "unknown"
            invalidate_unsent_quote(db, job)
            msg = db.get(Message, job.message_id)
            msg.processing_status = "failed"
            msg.updated_at = now()


def worker(stop):
    factory = get_session_factory()
    cycles = 0
    while not stop.is_set():
        try:
            if cycles % 1800 == 0:
                sweep(factory)
            cycles += 1
            if tick(factory):
                continue
        except Exception as e:
            log.warning("Worker unavailable (%s)", type(e).__name__)
        stop.wait(2)


@asynccontextmanager
async def lifespan(app):
    stop = threading.Event()
    if enabled():
        validate_settings()
        t = threading.Thread(target=worker, args=(stop,), daemon=True)
        t.start()
    try:
        yield
    finally:
        stop.set()
