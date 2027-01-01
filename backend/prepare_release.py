"""Validate existing core tables and optionally add two private service tables."""

import argparse
import os

from channel import Private, mappings
from database.connection import get_engine
from models import Conversation, Profile
from models.base import Base
from sqlalchemy import select, text


def prepare(engine, apply=False):
    with engine.begin() as conn:
        # Limit zero verifies every mapped column. No product or profile gets logged.
        for table in Base.metadata.sorted_tables:
            conn.execute(select(table).limit(0))
        total = conn.scalar(text("SELECT count(*) FROM products WHERE active"))
        print("Core columns available. Active catalogue count", total)
        if os.getenv("WHATSAPP_RETAILER_CONTEXTS_JSON", "").strip():
            for rid, cid in mappings().values():
                match = conn.scalar(
                    select(Conversation.id)
                    .join(Profile, Profile.id == Conversation.retailer_id)
                    .where(
                        Conversation.id == cid,
                        Conversation.retailer_id == rid,
                        Profile.role == "retailer",
                    )
                )
                if match is None:
                    raise SystemExit(
                        "A WhatsApp mapping is inconsistent. No changes made."
                    )
        if apply:
            conn.execute(text("CREATE SCHEMA IF NOT EXISTS orderspeak_private"))
            conn.execute(text("REVOKE ALL ON SCHEMA orderspeak_private FROM PUBLIC"))
            Private.metadata.create_all(conn)
        for table in Private.metadata.sorted_tables:
            conn.execute(select(table).limit(0))
        print("Channel tables available.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--apply-private",
        action="store_true",
        help="Create missing private queue and read marker tables only",
    )
    args = parser.parse_args()
    try:
        prepare(get_engine(), args.apply_private)
    except Exception as exc:
        raise SystemExit(
            "Preflight failed ("
            + type(exc).__name__
            + "). Check DB access, models, and private schema provision."
        ) from None
