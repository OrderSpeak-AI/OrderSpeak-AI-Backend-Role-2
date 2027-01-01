"""Process the retailer's authenticated conversation inside the caller's transaction."""

import os
import re
import unicodedata
from datetime import timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from models import Conversation, Order, OrderItem, Product, Profile
from routers import orders
from services.order_extraction_service import OrderExtractionService
from shop import now, number, rows
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

ACTIVE = ("draft", "needs_clarification", "ready")
WORDS = {
    "ڈالڈا": "dalda",
    "اولپرز": "olpers",
    "اولپر": "olpers",
    "ٹیپل": "tapal",
    "تپال": "tapal",
    "دودھ": "milk",
    "آئل": "oil",
    "تیل": "oil",
    "کینولا": "canola",
    "ککنگ": "cooking",
    "چائے": "tea",
    "دانےدار": "danedar",
    "لیٹر": "l",
    "گرام": "g",
    "ایک": "1",
    "دو": "2",
    "تین": "3",
    "چار": "4",
    "پانچ": "5",
    "چھ": "6",
    "سات": "7",
    "آٹھ": "8",
    "نو": "9",
    "دس": "10",
    "کارٹن": "carton",
    "کارٹنز": "carton",
    "پیکٹ": "unit",
    "بوتل": "unit",
    "بوتلیں": "unit",
    "کارٹون": "carton",
    "ڈبے": "unit",
    "اور": "and",
    "aik": "1",
    "ek": "1",
    "do": "2",
    "teen": "3",
    "char": "4",
    "chaar": "4",
    "panch": "5",
    "paanch": "5",
    "das": "10",
    "one": "1",
    "two": "2",
    "three": "3",
    "four": "4",
    "five": "5",
    "ten": "10",
    "litre": "l",
    "liter": "l",
    "litres": "l",
    "liters": "l",
    "ltr": "l",
    "grams": "g",
    "gram": "g",
    "gm": "g",
    "doodh": "milk",
    "dudh": "milk",
    "chai": "tea",
    "tel": "oil",
    "tail": "oil",
    "olper": "olpers",
    "cartons": "carton",
    "cartoon": "carton",
    "cartoons": "carton",
    "ctn": "carton",
    "packets": "unit",
    "packet": "unit",
    "bottles": "unit",
    "pieces": "unit",
    "piece": "unit",
    "bottle": "unit",
    "units": "unit",
    "pcs": "unit",
    "boxes": "unit",
    "aur": "and",
}
FILLER = set(
    "send me please need i want order of bhai mujhe ko bhej de dein dena do chahiye chahye ka ke ki wala wali k credit براہ کرم مجھے کے کی کا بھیج دیں دینا چاہیے والے والا".split()
) - {"do"}


def normalize(s):
    s = "".join(
        str(unicodedata.digit(c)) if c.isdecimal() else c for c in (s or "").casefold()
    )
    s = re.sub(r"['’]", "", s)
    s = re.sub(r"(?<=\d)(?=[a-z\u0600-\u06ff])", " ", s)
    s = re.sub(r"(?<=[a-z\u0600-\u06ff])(?=\d)", " ", s)
    return " ".join(WORDS.get(w, w) for w in re.findall(r"\d+(?:\.\d+)?|[^\W\d_]+", s))


def active(db, cid, lock=False):
    stmt = (
        select(Order)
        .where(Order.conversation_id == cid, Order.status.in_(ACTIVE))
        .order_by(Order.created_at.desc())
        .limit(2)
    )
    return db.scalars(stmt.with_for_update() if lock else stmt).all()


def reference(o):
    return f"{number(o)}-{o.revision}"


def extract(text):
    """Conservative local grammar. Ask Groq only when the grammar cannot parse every line."""
    items = []
    for part in re.split(r"[,،;\n]|\b(?:and|aur|اور)\b", text, flags=re.I):
        if not part.strip():
            continue
        if re.search(r"[-−]\s*\d|\d\s*/\s*\d", part):
            return []
        cleaned = normalize(part)
        qty = re.findall(r"(?<!\S)(\d+(?:\.\d+)?) (unit|carton)\b", cleaned)
        if len(qty) != 1:
            break
        value, unit = qty[0]
        if not value.isdigit() or len(value) > 4 or not 1 <= int(value) <= 1000:
            return []
        rest = re.sub(r"(?<!\S)\d+ (unit|carton)\b", "", cleaned)
        name = " ".join(w for w in rest.split() if w not in FILLER)
        if not name or not any(w.isalpha() and len(w) > 1 for w in name.split()):
            return []
        items.append(dict(mentioned_name=name, quantity=int(value), unit=unit))
    else:
        return items if len(items) <= 20 else []
    if os.getenv("GROQ_API_KEY") and os.getenv("GROQ_CHAT_MODEL"):
        parsed = OrderExtractionService.extract_order(text)
        if not parsed["clarification_needed"] and len(parsed["items"]) <= 20:
            return parsed["items"]
    return []


def choices(product_list, entry):
    def tokens(v):
        return set(normalize(v).split()) - FILLER

    terms = tokens(entry.get("mentioned_name"))
    brand = normalize(entry.get("brand"))
    size = normalize(entry.get("pack_size"))
    if not terms or not any(w.isalpha() and len(w) > 1 for w in terms):
        return []
    result = []
    for p in product_list:
        if not p.active:
            continue
        if brand and brand != normalize(p.brand):
            continue
        if size and size != normalize(p.pack_size):
            continue
        if terms <= tokens(f"{p.name} {p.brand or ''} {p.pack_size or ''}"):
            result.append(p)
    return result


def pending(o, question, **data):
    o.status = "needs_clarification"
    o.pending_details = dict(question=question, **data)
    return question


def quote(db, o, spec):
    """Resolve only explicit selections. Validate combined per-SKU stock."""
    skus = {e["sku"] for e in spec}
    by_sku = {
        p.sku: p
        for p in db.scalars(
            select(Product)
            .where(Product.sku.in_(skus))
            .order_by(Product.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    required = {}
    lines = []
    if not 1 <= len(spec) <= 20:
        return pending(o, "Please send an order with 1 to 20 items.")
    for e in spec:
        p = by_sku.get(e["sku"])
        qty = e["quantity"]
        unit = e["unit"]
        if (
            not p
            or not p.active
            or type(qty) != int
            or not 1 <= qty <= 1000
            or unit not in ("carton", "unit")
        ):
            return pending(
                o,
                "Check the product, unit and quantity (1–1000). Please resend the complete order.",
            )
        base = qty * (p.units_per_carton if unit == "carton" else 1)
        price = p.wholesale_carton_price if unit == "carton" else p.wholesale_unit_price
        required[p.id] = required.get(p.id, 0) + base
        if price is None or price <= 0 or base <= 0:
            return pending(
                o,
                f"{p.name} is unavailable in that unit. Please resend the complete order.",
            )
        if required[p.id] > p.available_units:
            return pending(
                o,
                f"Only {p.available_units} individual units of {p.name} are available. Please resend the complete order with your preferred quantity.",
            )
        lines.append(
            OrderItem(
                order_id=o.id,
                product_id=p.id,
                sku_snapshot=p.sku,
                name_snapshot=p.name,
                pack_snapshot=p.pack_size,
                unit=unit,
                quantity=qty,
                unit_price=price,
                base_units=base,
                line_total=price * qty,
                product_version=p.version,
                quoted_available_units=p.available_units,
            )
        )
    o.total = sum(x.line_total for x in lines)
    o.status = "draft"
    o.pending_details = {"review": True}
    db.add_all(lines)
    db.flush()
    return (
        "Your draft is awaiting the order clerk’s review. Stock has not been reserved."
    )


def resolve(db, o, entries):
    products = db.scalars(
        select(Product).where(Product.active).order_by(Product.sku)
    ).all()
    spec = []
    for i, e in enumerate(entries):
        if (
            type(e.get("quantity")) != int
            or not 1 <= e["quantity"] <= 1000
            or e.get("unit") not in ("unit", "carton")
        ):
            return pending(
                o,
                "Please resend the full order with a quantity and unit or carton for every product.",
            )
        matches = (
            choices(products, e)
            if "sku" not in e
            else [p for p in products if p.sku == e["sku"]]
        )
        if len(matches) != 1:
            if 1 < len(matches) <= 10:
                options = "\n".join(f"{j}. {p.name}" for j, p in enumerate(matches, 1))
                return pending(
                    o,
                    "Which one? Reply with its number.\n" + options,
                    entries=entries,
                    index=i,
                    options=[p.sku for p in matches],
                )
            return pending(
                o,
                "Please resend all items with the exact brand, product and pack size.",
            )
        spec.append(dict(sku=matches[0].sku, quantity=e["quantity"], unit=e["unit"]))
    return quote(db, o, spec)


def repeat(db, o, text, selection=None):
    stmt = (
        select(Order)
        .where(
            Order.retailer_id == o.retailer_id,
            Order.status.in_(["confirmed", "fulfilled"]),
        )
        .order_by(Order.confirmed_at.desc().nullslast(), Order.id)
    )
    if re.search("last week|haft|ہفت", text):
        today = now().astimezone(ZoneInfo("Asia/Karachi"))
        monday = today.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(
            days=today.weekday()
        )
        stmt = stmt.where(
            Order.confirmed_at >= monday - timedelta(days=7),
            Order.confirmed_at < monday,
        )
    previous = db.scalars(stmt.limit(10)).all()
    if selection:
        previous = [p for p in previous if str(p.id) == selection]
    if not previous:
        return pending(o, "No matching previous order. Please send your full order.")
    if len(previous) > 1 and "last order" not in text:
        return pending(
            o,
            "Which order? Reply with a number.\n"
            + "\n".join(
                f"{i}. {number(p)} · PKR {p.total:,.2f}"
                for i, p in enumerate(previous, 1)
            ),
            previous=[str(p.id) for p in previous],
            request=text,
        )
    src = previous[0]
    old = rows(db, src)
    oils = [i for i in old if re.search(r"\boil\b", normalize(i.name_snapshot))]
    double = bool(re.search(r"\b(double|twice|دگنا|ڈبل)\b", text))
    if double and (len(oils) != 1 or not re.search("oil|تیل|آئل", text)):
        return pending(
            o, "Please specify which oil and quantity by sending the full order."
        )
    if re.search(
        r"\d|except|remove|add|کم|نکال|بدل|change|half|triple|instead|without|minus|extra",
        text,
    ):
        return pending(o, "Please resend all items with the new quantities and sizes.")
    o.source_order_id = src.id
    return quote(
        db,
        o,
        [
            dict(
                sku=i.sku_snapshot,
                quantity=i.quantity * (2 if double and i in oils else 1),
                unit=i.unit,
            )
            for i in old
        ],
    )


def review(db, o):
    if o.status != "draft" or not (o.pending_details or {}).get("review"):
        return None
    lines = rows(db, o)
    if not lines:
        return None
    o.status = "ready"
    o.updated_at = now()
    o.pending_details = {"reference": reference(o)}
    return "\n".join(
        [f"Order {number(o)}"]
        + [
            f"{x.quantity} {x.unit} × {x.name_snapshot} @ {x.unit_price:,.2f} = {x.line_total:,.2f}"
            for x in lines
        ]
        + [
            f"Total PKR {o.total:,.2f}",
            f"Reply CONFIRM {reference(o)} or CANCEL {reference(o)}.",
        ]
    )


def approve(db, o):
    # Order and conversation are locked first. All products are locked in id order.
    lines = rows(db, o)
    products = {
        p.id: p
        for p in db.scalars(
            select(Product)
            .where(Product.id.in_([i.product_id for i in lines]))
            .order_by(Product.id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    }
    if not lines:
        return "Order has no items. Please ask the clerk."
    for i in lines:
        p = products.get(i.product_id)
        if (
            not p
            or not p.active
            or p.version != i.product_version
            or p.sku != i.sku_snapshot
            or p.name != i.name_snapshot
            or p.pack_size != i.pack_snapshot
            or p.available_units != i.quoted_available_units
            or (
                p.wholesale_carton_price
                if i.unit == "carton"
                else p.wholesale_unit_price
            )
            != i.unit_price
            or i.base_units
            != i.quantity * (p.units_per_carton if i.unit == "carton" else 1)
        ):
            spec = [
                dict(sku=x.sku_snapshot, quantity=x.quantity, unit=x.unit)
                for x in lines
            ]
            clear(db, o)
            return (
                "The quote changed. Please review the new details before approval. "
                + quote(db, o, spec)
            )
    # The original order service commits. A nested session keeps that commit inside
    # our transaction together with the unique inbound ID and follow-up reply.
    o.status = "draft"
    db.flush()
    with Session(
        bind=db.connection(), join_transaction_mode="create_savepoint"
    ) as inner:
        orders.confirm_order(o.id, inner)
    db.refresh(o)
    return f"Confirmed {number(o)}. Total PKR {o.total:,.2f}."


def clear(db, o):
    db.execute(delete(OrderItem).where(OrderItem.order_id == o.id))
    o.total = Decimal("0")
    o.pending_details = None
    o.revision += 1
    o.updated_at = now()
    o.source_order_id = None
    db.flush()


def receive(db, cid, text):
    """Only call after verifying channel identity. No model response can approve stock."""
    conv = db.get(Conversation, cid, with_for_update=True)
    retailer = db.get(Profile, conv.retailer_id)
    if retailer.role != "retailer":
        raise ValueError("Invalid retailer")
    opened = active(db, cid, True)
    if len(opened) > 1:
        return None, "Several drafts are open. Ask the order clerk to resolve them."
    o = opened[0] if opened else None
    if o and o.retailer_id != retailer.id:
        raise ValueError("Conversation owner mismatch")
    raw = text.strip().casefold()
    cmd = re.fullmatch(r"(confirm|cancel|تصدیق|منسوخ)\s+(os-[a-f0-9]{12}-\d+)", raw)
    if cmd:
        if (
            not o
            or reference(o).casefold() != cmd[2]
            or o.status != "ready"
            or (o.pending_details or {}).get("reference") != reference(o)
        ):
            return (
                None,
                "That quote is no longer active. Please check your latest summary.",
            )
        if cmd[1] in ("cancel", "منسوخ"):
            o.status = "cancelled"
            o.updated_at = now()
            return o, "Draft cancelled. No inventory was reserved."
        return o, approve(db, o)
    if re.match(r"^(confirm|cancel|yes|ok|تصدیق|منسوخ)\b", raw):
        return (
            o,
            "Please use the full confirmation or cancellation code from your latest summary.",
        )
    if raw in ("hi", "hello", "salam", "assalamualaikum", "السلام علیکم"):
        return (
            o,
            "Welcome to OrderSpeak AI. Send your order with the brand, size, quantity and unit or carton.",
        )
    if o and o.status == "ready":
        return (
            o,
            "A quote is awaiting approval. Confirm or cancel it with the full code before sending a new order.",
        )
    if o and o.status == "draft":
        return (
            o,
            "Your order is awaiting clerk review. Please ask the clerk to cancel it before sending a replacement.",
        )
    if not o:
        o = Order(
            retailer_id=retailer.id,
            retailer_name_snapshot=retailer.shop_name or retailer.name,
            conversation_id=cid,
            status="draft",
            total=0,
        )
        db.add(o)
        db.flush()
    state = o.pending_details or {}
    if state.get("options") or state.get("previous"):
        options = state.get("options") or state["previous"]
        if raw.isdecimal() and len(raw) < 3 and 1 <= int(raw) <= len(options):
            choice = options[int(raw) - 1]
            clear(db, o)
            if "previous" in state:
                return o, repeat(db, o, state["request"], choice)
            entries = state["entries"]
            entries[state["index"]]["sku"] = choice
            return o, resolve(db, o, entries)
        if not raw.startswith("replace "):
            return o, state[
                "question"
            ] + "\nOr send REPLACE followed by the complete order."
        raw = raw[8:]
    clear(db, o)
    if re.search(r"\b(repeat|last week|last order|pichl\w*|پچھل\w*)\b", raw):
        return o, repeat(db, o, raw)
    entries = extract(raw)
    if not entries:
        return o, pending(
            o,
            "Please resend all items with quantities, units or cartons, brand and size.",
        )
    return o, resolve(db, o, entries)
