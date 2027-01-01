"""HTTP entry point for the deployed OrderSpeak service."""

import os

import channel
import inbox
import shop
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from routers.me import router as me_router

app = FastAPI(
    lifespan=channel.lifespan,
    title="OrderSpeak",
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        x.strip().rstrip("/")
        for x in os.getenv("DASHBOARD_ORIGINS", "http://localhost:3010").split(",")
        if x.strip() and "*" not in x
    ],
    allow_methods=["GET", "POST", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "Idempotency-Key"],
)
app.include_router(me_router)
app.include_router(shop.router)


@app.get("/health")
def health():
    return {"status": "healthy", "service": "orderspeak-api"}


app.include_router(inbox.router)
app.include_router(channel.router)


@app.middleware("http")
async def dont_cache(request, call_next):
    r = await call_next(request)
    r.headers["Cache-Control"] = "private, no-store"
    return r


@app.get("/ready")
def ready():
    from database.connection import get_engine
    from fastapi import HTTPException
    from models import (
        Conversation,
        InventoryMovement,
        Order,
        OrderItem,
        Product,
        Profile,
    )
    from models.message import Message
    from sqlalchemy import select

    try:
        with get_engine().connect() as conn:
            for entity in (
                Profile,
                Conversation,
                Message,
                Product,
                Order,
                OrderItem,
                InventoryMovement,
                channel.Job,
                channel.Cursor,
            ):
                conn.execute(select(entity.__table__).limit(0))
        if not os.getenv("SUPABASE_URL") or not os.getenv("SUPABASE_ANON_KEY"):
            raise ValueError()
    except Exception:
        raise HTTPException(503, "Database or auth configuration unavailable")
    return {"database": "available", "whatsappEnabled": channel.enabled()}
