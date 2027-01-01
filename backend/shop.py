"""OrderSpeak dashboard data contract. Prices are Decimal until the HTTP boundary."""

import csv
import io
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from uuid import UUID

from database.connection import get_db
from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile
from models import Order, OrderItem, Product, Profile
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas
from routers import orders, products
from routers.me import get_me
from sqlalchemy import String, cast, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

router = APIRouter(prefix="/api/v1", dependencies=[Depends(get_me)])


def now():
    return datetime.now(timezone.utc)


def manager(user=Depends(get_me)):
    if user["role"] != "inventory_manager":
        raise HTTPException(403, "Inventory manager access required")


def required(row):
    if row is None:
        raise HTTPException(404, "Record not found")
    return row


def number(order):
    return "OS-" + order.id.hex[:12].upper()


def rows(db, order):
    return db.scalars(
        select(OrderItem).where(OrderItem.order_id == order.id).order_by(OrderItem.id)
    ).all()


def display_name(name, size):
    # The Nuxt table displays the pack next to the product name.
    return (name or "").removesuffix(" " + size) if size else (name or "")


def item_view(i):
    return dict(
        id=i.id,
        productId=i.product_id,
        sku=i.sku_snapshot or "",
        productName=display_name(i.name_snapshot, i.pack_snapshot),
        packSize=i.pack_snapshot or "",
        quantity=i.quantity,
        unit=i.unit,
        unitPrice=float(i.unit_price),
        lineTotal=float(i.line_total),
    )


def order_view(o, items, detail=False):
    waiting = o.status == "needs_clarification"
    total = None if waiting else float(o.total)
    result = dict(
        id=o.id,
        orderNumber=number(o),
        customerId=o.retailer_id,
        customerName=o.retailer_name_snapshot or "Retailer",
        status=o.status,
        subtotal=total,
        total=total,
        conversationId=o.conversation_id,
        hasInvoice=o.status in ("confirmed", "fulfilled"),
        createdAt=o.created_at,
        confirmedAt=o.confirmed_at,
        updatedAt=o.updated_at,
    )
    if detail:
        result["items"] = [item_view(i) for i in items]
    else:
        result["itemCount"] = len(items)
    return result


def summaries(db, records):
    grouped = defaultdict(list)
    if records:
        for item in db.scalars(
            select(OrderItem).where(OrderItem.order_id.in_([o.id for o in records]))
        ):
            grouped[item.order_id].append(item)
    return [order_view(o, grouped[o.id]) for o in records]


def product_view(p):
    return dict(
        id=p.id,
        sku=p.sku,
        name=display_name(p.name, p.pack_size),
        brand=p.brand or "",
        category=p.category or "",
        packSize=p.pack_size or "",
        unitsPerCarton=p.units_per_carton,
        wholesaleUnitPrice=float(p.wholesale_unit_price),
        wholesaleCartonPrice=float(p.wholesale_carton_price)
        if p.wholesale_carton_price is not None
        else None,
        retailUnitPrice=float(p.retail_price) if p.retail_price is not None else None,
        stockUnits=p.available_units,
        isLowStock=p.available_units <= 5,
        updatedAt=p.updated_at,
    )


def paginate(db, stmt, page, size, convert):
    count = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    records = db.scalars(stmt.limit(size).offset((page - 1) * size)).all()
    return dict(total=count, page=page, pageSize=size, items=convert(records))


@router.get("/products")
def catalogue(
    search: str = "",
    category: str = "",
    brand: str = "",
    isLowStock: bool | None = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(10, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(Product).where(Product.active.is_(True))
    if search.strip():
        stmt = stmt.where(
            or_(
                *(
                    x.icontains(search.strip(), autoescape=True)
                    for x in (
                        Product.sku,
                        Product.name,
                        Product.brand,
                        Product.category,
                    )
                )
            )
        )
    if category:
        stmt = stmt.where(Product.category == category)
    if brand:
        stmt = stmt.where(Product.brand == brand)
    if isLowStock is not None:
        stmt = stmt.where(
            Product.available_units <= 5 if isLowStock else Product.available_units > 5
        )
    return paginate(
        db,
        stmt.order_by(Product.name, Product.id),
        page,
        pageSize,
        lambda rr: list(map(product_view, rr)),
    )


@router.get("/products/{pid}")
def product(pid: UUID, db: Session = Depends(get_db)):
    return product_view(required(db.get(Product, pid)))


@router.patch("/products/{pid}", dependencies=[Depends(manager)])
def edit(pid: UUID, payload: products.ProductUpdate, db: Session = Depends(get_db)):
    values = payload.model_dump(exclude_unset=True)
    if any(
        v is None
        or (k != "stockUnits" and (v > 100000000 or v != v.quantize(Decimal(".01"))))
        or (k == "stockUnits" and v > 2_000_000_000)
        for k, v in values.items()
    ):
        raise HTTPException(422, "Invalid inventory amount or price precision")
    target = required(db.get(Product, pid, with_for_update=True))
    target.updated_at = now()
    products.update_product(pid, payload, db)
    return product_view(target)


def parse_csv(data):
    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(413, "CSV exceeds 2 MB")
    try:
        reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig")), strict=True)
        names = reader.fieldnames or []
        if not names or len(set(names)) != len(names):
            raise ValueError("Missing or duplicate headers")
        mapping = {
            "product_id": "sku",
            "product_name": "name",
            "retail_unit_price_pkr": "retail_price",
            "retail_unit_price": "retail_price",
            "carton_price_pkr": "wholesale_carton_price",
            "wholesale_unit_price_pkr": "wholesale_unit_price",
            "demo_stock_units": "available_units",
            "stock_units": "available_units",
        }
        reader.fieldnames = [mapping.get(k.strip(), k.strip()) for k in names]
        if len(set(reader.fieldnames)) != len(names):
            raise ValueError("Duplicate mapped column")
        items = {}
        for n, raw in enumerate(reader, 1):
            if n > 5000 or None in raw or None in raw.values():
                raise ValueError("Check row length or 5000 row limit")
            row = {k: v.strip() for k, v in raw.items()}
            sku = row.get("sku", "")
            if (
                not sku
                or not row.get("name")
                or sku in items
                or len(sku) > 100
                or len(row["name"]) > 255
            ):
                raise ValueError(f"Invalid or duplicate SKU/name at row {n}")
            values = {
                k: row.get(k) or None
                for k in ("sku", "name", "brand", "category", "pack_size")
            }
            for k in ("retail_price", "wholesale_carton_price", "wholesale_unit_price"):
                if not row.get(k) and k != "wholesale_unit_price":
                    continue
                price = Decimal(row.get(k, ""))
                if (
                    not price.is_finite()
                    or not 0 < price <= 100000000
                    or price != price.quantize(Decimal(".01"))
                ):
                    raise ValueError(f"Check price at row {n}")
                values[k] = price
            for k in ("units_per_carton", "available_units"):
                if row.get(k):
                    qty = int(row[k])
                    if (
                        not (1 if k == "units_per_carton" else 0)
                        <= qty
                        <= (100000 if k == "units_per_carton" else 2_000_000_000)
                    ):
                        raise ValueError(f"Invalid units at row {n}")
                    values[k] = qty
            items[sku] = values
        if not items:
            raise ValueError("CSV is empty")
        return items
    except (InvalidOperation, ValueError, csv.Error, UnicodeError) as e:
        raise HTTPException(
            422, "Check CSV format, duplicate SKUs, quantities and prices"
        ) from e


@router.post("/products/import", dependencies=[Depends(manager)])
def import_products(file: UploadFile = File(...), db: Session = Depends(get_db)):
    data = parse_csv(file.file.read(2 * 1024 * 1024 + 1))
    existing = {
        p.sku: p
        for p in db.scalars(
            select(Product)
            .where(Product.sku.in_(list(data)))
            .order_by(Product.id)
            .with_for_update()
        )
    }
    for sku, fields in data.items():
        if sku not in existing:
            db.add(Product(**fields))
        else:
            p = existing[sku]
            if not p.active:
                raise HTTPException(409, "Inactive SKU in file")
            for k, v in fields.items():
                setattr(p, k, v)
            p.version += 1
            p.updated_at = now()
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "Import conflict. No changes saved.")
    return dict(
        createdCount=len(data) - len(existing),
        updatedCount=len(existing),
        skippedCount=0,
        errors=[],
    )


def customers_view(db, profiles):
    stats = {
        pid: (n, last)
        for pid, n, last in db.execute(
            select(Order.retailer_id, func.count(), func.max(Order.created_at))
            .where(Order.retailer_id.in_([p.id for p in profiles]))
            .group_by(Order.retailer_id)
        )
    }
    return [
        dict(
            id=p.id,
            shopName=p.shop_name or p.name,
            ownerName=p.name,
            phone="",
            area="",
            city="",
            totalOrders=stats.get(p.id, (0, None))[0],
            lastOrderAt=stats.get(p.id, (0, None))[1],
        )
        for p in profiles
    ]


@router.get("/customers")
def customers(
    search: str = "",
    page: int = Query(1, ge=1),
    pageSize: int = Query(10, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(Profile).where(Profile.role == "retailer")
    if search:
        stmt = stmt.where(
            or_(
                Profile.name.icontains(search, autoescape=True),
                Profile.shop_name.icontains(search, autoescape=True),
            )
        )
    return paginate(
        db,
        stmt.order_by(Profile.name, Profile.id),
        page,
        pageSize,
        lambda rr: customers_view(db, rr),
    )


@router.get("/customers/{pid}")
def customer(pid: UUID, db: Session = Depends(get_db)):
    return customers_view(
        db,
        [
            required(
                db.scalar(
                    select(Profile).where(Profile.role == "retailer", Profile.id == pid)
                )
            )
        ],
    )[0]


@router.get("/orders")
def listing(
    search: str = "",
    status: str = "",
    customerId: UUID | None = None,
    page: int = Query(1, ge=1),
    pageSize: int = Query(10, ge=1, le=200),
    db: Session = Depends(get_db),
):
    stmt = select(Order)
    if customerId:
        stmt = stmt.where(Order.retailer_id == customerId)
    if status:
        stmt = stmt.where(Order.status == status)
    if search:
        token = search.strip().upper().removeprefix("OS-").replace("-", "")
        stmt = stmt.where(
            or_(
                Order.retailer_name_snapshot.icontains(search, autoescape=True),
                func.replace(cast(Order.id, String), "-", "").istartswith(
                    token, autoescape=True
                ),
            )
        )
    return paginate(
        db,
        stmt.order_by(Order.created_at.desc(), Order.id),
        page,
        pageSize,
        lambda rr: summaries(db, rr),
    )


@router.get("/orders/{oid}")
def detail(oid: UUID, db: Session = Depends(get_db)):
    o = required(db.get(Order, oid))
    return order_view(o, rows(db, o), True)


@router.post("/orders/{oid}/cancel")
def cancel(oid: UUID, db: Session = Depends(get_db)):
    o = required(db.get(Order, oid, with_for_update=True))
    if o.status in ("needs_clarification", "ready"):
        o.status = "draft"
    orders.cancel_order(oid, db)
    return detail(oid, db)


@router.post("/orders/{oid}/fulfil")
def fulfil(oid: UUID, db: Session = Depends(get_db)):
    o = required(db.get(Order, oid, with_for_update=True))
    if o.status == "confirmed":
        o.updated_at = now()
    orders.fulfil_order(oid, db)
    return detail(oid, db)


@router.get("/dashboard/summary")
def summary(db: Session = Depends(get_db)):
    recent = select(Order).order_by(Order.created_at.desc(), Order.id)
    counts = dict(
        db.execute(select(Order.status, func.count()).group_by(Order.status)).all()
    )
    value = (
        db.scalar(
            select(func.sum(Order.total)).where(
                Order.status.in_(["confirmed", "fulfilled"])
            )
        )
        or 0
    )
    low = (
        select(Product)
        .where(Product.active, Product.available_units <= 5)
        .order_by(Product.available_units, Product.name)
        .limit(10)
    )
    return dict(
        totalOrders=sum(counts.values()),
        confirmedOrderValue=float(value),
        pendingRequests=sum(
            counts.get(s, 0) for s in ("draft", "ready", "needs_clarification")
        ),
        needsClarificationCount=counts.get("needs_clarification", 0),
        recentOrders=summaries(db, db.scalars(recent.limit(8)).all()),
        clarificationOrders=summaries(
            db,
            db.scalars(
                recent.where(Order.status == "needs_clarification").limit(8)
            ).all(),
        ),
        lowStockProducts=[product_view(p) for p in db.scalars(low)],
    )


def invoice_pdf(db, o):
    data = orders.get_order_invoice(o.id, db)
    if (
        not data["items"]
        or sum(i["line_total"] for i in data["items"]) != o.total
        or any(
            i["quantity"] * i["unit_price"] != i["line_total"] for i in data["items"]
        )
    ):
        raise HTTPException(409, "Invoice mismatch. Please request a review.")
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4)
    c.setTitle("OrderSpeak AI " + number(o))

    def header():
        c.setFillColor(colors.HexColor("#034541"))
        c.setFont("Helvetica-Bold", 19)
        c.drawString(38, 782, "OrderSpeak AI")
        c.setFont("Helvetica-Bold", 13)
        c.drawRightString(556, 782, "INVOICE   " + number(o))
        c.setFont("Helvetica", 10)
        c.drawString(38, 751, (o.retailer_name_snapshot or "Retailer")[:55])
        c.drawRightString(
            556, 751, (o.confirmed_at or o.created_at).strftime("%d %b %Y")
        )
        c.setFillColor(colors.HexColor("#E5F3EF"))
        c.rect(35, 704, 525, 26, fill=1, stroke=0)
        c.setFillColor(colors.HexColor("#172828"))
        c.setFont("Helvetica-Bold", 10)
        c.drawString(42, 713, "Product / SKU")
        for x, label in [(358, "Quantity"), (445, "Price (PKR)"), (551, "Total (PKR)")]:
            c.drawRightString(x, 713, label)
        c.setFont("Helvetica", 9)
        c.drawString(38, 42, str(o.id))
        c.drawRightString(555, 42, f"Page {c.getPageNumber()}")
        return 681

    y = header()
    for i in sorted(data["items"], key=lambda v: v["sku"] or ""):
        lines = simpleSplit(f"{i['product_name']}  ·  {i['sku']}", "Helvetica", 9, 234)
        if y - len(lines) * 13 < 110:
            c.showPage()
            y = header()
        c.setFont("Helvetica", 9)
        for x, t in [
            (358, f"{i['quantity']} {i['unit']}"),
            (445, f"{i['unit_price']:,.2f}"),
            (551, f"{i['line_total']:,.2f}"),
        ]:
            c.drawRightString(x, y, t)
        for line in lines:
            c.drawString(42, y, line)
            y -= 13
        y -= 13
    c.setStrokeColor(colors.HexColor("#88A8A3"))
    c.line(38, y, 556, y)
    c.setFont("Helvetica-Bold", 14)
    c.drawRightString(551, y - 28, f"Total    PKR {o.total:,.2f}")
    c.save()
    return out.getvalue()


@router.get("/orders/{oid}/invoice")
def invoice(oid: UUID, db: Session = Depends(get_db)):
    o = required(db.get(Order, oid))
    return Response(
        invoice_pdf(db, o),
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{number(o)}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )
