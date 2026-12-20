
# from uuid import UUID

# from fastapi import APIRouter, Depends, HTTPException, Query
# from sqlalchemy import or_, select
# from sqlalchemy.orm import Session

# from database.connection import get_db
# from models.product import Product
# from schemas.product import ProductResponse

# router = APIRouter(
#     prefix="/api/products",
#     tags=["Products"],
# )


# @router.get("/", response_model=list[ProductResponse])
# def get_products(
#     search: str | None = Query(default=None, description="Search products"),
#     skip: int = Query(default=0, ge=0),
#     limit: int = Query(default=50, ge=1, le=100),
#     db: Session = Depends(get_db),
# ):
#     """Get active products, optionally filtered by a search term."""

#     statement = select(Product).where(Product.active.is_(True))

#     if search:
#         search_term = f"%{search.strip()}%"
#         statement = statement.where(
#             or_(
#                 Product.name.ilike(search_term),
#                 Product.brand.ilike(search_term),
#                 Product.sku.ilike(search_term),
#                 Product.category.ilike(search_term),
#             )
#         )

#     statement = statement.order_by(Product.name).offset(skip).limit(limit)

#     return db.scalars(statement).all()


# @router.get("/{product_id}", response_model=ProductResponse)
# def get_product(
#     product_id: UUID,
#     db: Session = Depends(get_db),
# ):
#     """Get a single active product by its ID."""

#     statement = select(Product).where(
#         Product.id == product_id,
#         Product.active.is_(True),
#     )

#     product = db.scalar(statement)

#     if product is None:
#         raise HTTPException(
#             status_code=404,
#             detail="Product not found",
#         )

#     return product

from uuid import UUID
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session
import csv
import io
from decimal import Decimal, InvalidOperation
from math import ceil
from sqlalchemy import func, or_, select
from fastapi import File, UploadFile
from database.connection import get_db
from models.product import Product
from schemas.product import ProductResponse

router = APIRouter(
    prefix="/api/products",
    tags=["Products"],
)


class ProductUpdate(BaseModel):
    wholesaleUnitPrice: Decimal | None = Field(default=None, gt=0)
    wholesaleCartonPrice: Decimal | None = Field(default=None, gt=0)
    retailUnitPrice: Decimal | None = Field(default=None, gt=0)
    stockUnits: int | None = Field(default=None, ge=0)


# @router.get("/", response_model=list[ProductResponse])
# def get_products(
#     search: str | None = Query(default=None, description="Search products"),
#     skip: int = Query(default=0, ge=0),
#     limit: int = Query(default=50, ge=1, le=100),
#     db: Session = Depends(get_db),
# ):
#     """Get active products, optionally filtered by a search term."""

#     statement = select(Product).where(Product.active.is_(True))

#     if search:
#         search_term = f"%{search.strip()}%"
#         statement = statement.where(
#             or_(
#                 Product.name.ilike(search_term),
#                 Product.brand.ilike(search_term),
#                 Product.sku.ilike(search_term),
#                 Product.category.ilike(search_term),
#             )
#         )

#     statement = statement.order_by(Product.name).offset(skip).limit(limit)

#     return db.scalars(statement).all()

@router.get("/")
def get_products(
    search: str | None = Query(default=None, description="Search products"),
    is_low_stock: bool | None = Query(default=None, alias="isLowStock"),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100, alias="pageSize"),
    db: Session = Depends(get_db),
):
    """Get active products with search, low-stock filtering, and pagination."""

    statement = select(Product).where(Product.active.is_(True))
    count_statement = select(func.count(Product.id)).where(
        Product.active.is_(True)
    )

    if search and search.strip():
        search_term = f"%{search.strip()}%"
        filters = or_(
            Product.name.ilike(search_term),
            Product.brand.ilike(search_term),
            Product.sku.ilike(search_term),
            Product.category.ilike(search_term),
        )
        statement = statement.where(filters)
        count_statement = count_statement.where(filters)

    # Low-stock threshold is 5 units.
    if is_low_stock is True:
        statement = statement.where(Product.available_units <= 5)
        count_statement = count_statement.where(Product.available_units <= 5)
    elif is_low_stock is False:
        statement = statement.where(Product.available_units > 5)
        count_statement = count_statement.where(Product.available_units > 5)

    total = db.scalar(count_statement) or 0

    products = db.scalars(
        statement.order_by(Product.name, Product.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": ceil(total / page_size) if total else 0,
        "items": [
            ProductResponse.model_validate(product)
            for product in products
        ],
    }


@router.get("/{product_id}", response_model=ProductResponse)
def get_product(
    product_id: UUID,
    db: Session = Depends(get_db),
):
    """Get a single active product by its ID."""

    statement = select(Product).where(
        Product.id == product_id,
        Product.active.is_(True),
    )

    product = db.scalar(statement)

    if product is None:
        raise HTTPException(
            status_code=404,
            detail="Product not found",
        )

    return product


@router.patch("/{product_id}")
def update_product(
    product_id: UUID,
    payload: ProductUpdate,
    db: Session = Depends(get_db),
):
    """Update product prices and available stock."""

    product = db.scalar(
        select(Product)
        .where(
            Product.id == product_id,
            Product.active.is_(True),
        )
        .with_for_update()
    )

    if product is None:
        raise HTTPException(
            status_code=404,
            detail="Product not found",
        )

    updates = payload.model_dump(exclude_unset=True)

    if not updates:
        raise HTTPException(
            status_code=400,
            detail="At least one field must be provided",
        )

    field_mapping = {
        "wholesaleUnitPrice": "wholesale_unit_price",
        "wholesaleCartonPrice": "wholesale_carton_price",
        "retailUnitPrice": "retail_price",
        "stockUnits": "available_units",
    }

    for request_field, model_field in field_mapping.items():
        if request_field in updates:
            setattr(product, model_field, updates[request_field])

    # Increment product version so existing order quotes can detect changes
    product.version += 1

    db.commit()
    db.refresh(product)

    return {
        "message": "Product updated successfully",
        "product": {
            "id": product.id,
            "sku": product.sku,
            "name": product.name,
            "wholesale_unit_price": product.wholesale_unit_price,
            "wholesale_carton_price": product.wholesale_carton_price,
            "retail_price": product.retail_price,
            "available_units": product.available_units,
            "version": product.version,
        },
    }


# @router.post("/import")
# async def import_products(
#     file: UploadFile = File(...),
#     db: Session = Depends(get_db),
# ):
#     """Import products from a CSV file."""

#     if not file.filename or not file.filename.lower().endswith(".csv"):
#         raise HTTPException(
#             status_code=400,
#             detail="Only CSV files are supported",
#         )

#     content = await file.read()

#     if not content:
#         raise HTTPException(
#             status_code=400,
#             detail="Uploaded file is empty",
#         )

#     try:
#         decoded_content = content.decode("utf-8-sig")
#         reader = csv.DictReader(io.StringIO(decoded_content))
#     except UnicodeDecodeError:
#         raise HTTPException(
#             status_code=400,
#             detail="CSV file must use UTF-8 encoding",
#         )

#     required_columns = {
#         "sku",
#         "name",
#         "wholesale_unit_price",
#     }

#     if not reader.fieldnames or not required_columns.issubset(
#         set(reader.fieldnames)
#     ):
#         raise HTTPException(
#             status_code=400,
#             detail=(
#                 "CSV must contain these columns: "
#                 "sku, name, wholesale_unit_price"
#             ),
#         )

#     products_to_create = []
#     seen_skus = set()

#     try:
#         for row_number, row in enumerate(reader, start=2):
#             sku = (row.get("sku") or "").strip()
#             name = (row.get("name") or "").strip()

#             if not sku or not name:
#                 raise ValueError(
#                     f"Row {row_number}: SKU and name are required"
#                 )

#             if sku in seen_skus:
#                 raise ValueError(
#                     f"Row {row_number}: Duplicate SKU '{sku}' in CSV"
#                 )

#             seen_skus.add(sku)

#             wholesale_unit_price = Decimal(
#                 row["wholesale_unit_price"].strip()
#             )

#             if wholesale_unit_price <= 0:
#                 raise ValueError(
#                     f"Row {row_number}: Wholesale unit price must be positive"
#                 )

#             def optional_decimal(column):
#                 value = (row.get(column) or "").strip()
#                 if not value:
#                     return None

#                 amount = Decimal(value)

#                 if amount < 0:
#                     raise ValueError(
#                         f"Row {row_number}: {column} cannot be negative"
#                     )

#                 return amount

#             def optional_integer(column, default):
#                 value = (row.get(column) or "").strip()

#                 if not value:
#                     return default

#                 number = int(value)

#                 if number < 0:
#                     raise ValueError(
#                         f"Row {row_number}: {column} cannot be negative"
#                     )

#                 return number

#             products_to_create.append(
#                 Product(
#                     sku=sku,
#                     name=name,
#                     brand=(row.get("brand") or "").strip() or None,
#                     pack_size=(row.get("pack_size") or "").strip() or None,
#                     category=(row.get("category") or "").strip() or None,
#                     units_per_carton=optional_integer(
#                         "units_per_carton", 1
#                     ),
#                     wholesale_unit_price=wholesale_unit_price,
#                     wholesale_carton_price=optional_decimal(
#                         "wholesale_carton_price"
#                     ),
#                     retail_price=optional_decimal("retail_price"),
#                     available_units=optional_integer(
#                         "available_units", 0
#                     ),
#                 )
#             )

#     except (ValueError, InvalidOperation) as exc:
#         raise HTTPException(
#             status_code=400,
#             detail=f"Invalid CSV data: {exc}",
#         )

#     if not products_to_create:
#         raise HTTPException(
#             status_code=400,
#             detail="CSV contains no product records",
#         )

#     existing_skus = set(
#         db.scalars(
#             select(Product.sku).where(
#                 Product.sku.in_(seen_skus)
#             )
#         ).all()
#     )

#     if existing_skus:
#         raise HTTPException(
#             status_code=409,
#             detail=f"These SKUs already exist: {', '.join(sorted(existing_skus))}",
#         )

#     try:
#         db.add_all(products_to_create)
#         db.commit()

#     except Exception:
#         db.rollback()
#         raise HTTPException(
#             status_code=500,
#             detail="Failed to import products",
#         )

#     return {
#         "message": "Products imported successfully",
#         "imported_count": len(products_to_create),
#     }

@router.post("/import")
async def import_products(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Import products from either the standard or OrderSpeak CSV format."""

    if not file.filename or not file.filename.lower().endswith(".csv"):
        raise HTTPException(
            status_code=400,
            detail="Only CSV files are supported",
        )

    content = await file.read()

    if not content:
        raise HTTPException(
            status_code=400,
            detail="Uploaded file is empty",
        )

    try:
        decoded_content = content.decode("utf-8-sig")
        reader = csv.DictReader(io.StringIO(decoded_content))

        if not reader.fieldnames:
            raise HTTPException(
                status_code=400,
                detail="CSV file has no column headers",
            )

        # Remove accidental spaces from column headers.
        reader.fieldnames = [
            column.strip() for column in reader.fieldnames
        ]

    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400,
            detail="CSV file must use UTF-8 encoding",
        )

    columns = set(reader.fieldnames)

    # Support both the original CSV format and the OrderSpeak dataset.
    if {
        "product_id",
        "product_name",
        "wholesale_unit_price_pkr",
    }.issubset(columns):

        column_mapping = {
            "sku": "product_id",
            "name": "product_name",
            "wholesale_unit_price": "wholesale_unit_price_pkr",
            "wholesale_carton_price": "carton_price_pkr",
            "retail_price": "retail_unit_price_pkr",
            "available_units": "demo_stock_units",
            "brand": "brand",
            "category": "category",
            "pack_size": "pack_size",
            "units_per_carton": "units_per_carton",
        }

    elif {
        "sku",
        "name",
        "wholesale_unit_price",
    }.issubset(columns):

        column_mapping = {
            "sku": "sku",
            "name": "name",
            "wholesale_unit_price": "wholesale_unit_price",
            "wholesale_carton_price": "wholesale_carton_price",
            "retail_price": "retail_price",
            "available_units": "available_units",
            "brand": "brand",
            "category": "category",
            "pack_size": "pack_size",
            "units_per_carton": "units_per_carton",
        }

    else:
        raise HTTPException(
            status_code=400,
            detail=(
                "Unsupported CSV format. Required columns are either "
                "product_id, product_name, wholesale_unit_price_pkr "
                "or sku, name, wholesale_unit_price."
            ),
        )

    products_to_create = []
    seen_skus = set()

    try:
        for row_number, row in enumerate(reader, start=2):

            def get_value(field):
                column = column_mapping.get(field)

                if not column:
                    return ""

                return (row.get(column) or "").strip()

            sku = get_value("sku")
            name = get_value("name")

            if not sku or not name:
                raise ValueError(
                    f"Row {row_number}: SKU and name are required"
                )

            if sku in seen_skus:
                raise ValueError(
                    f"Row {row_number}: Duplicate SKU '{sku}' in CSV"
                )

            seen_skus.add(sku)

            wholesale_unit_price = Decimal(
                get_value("wholesale_unit_price")
            )

            if (
                not wholesale_unit_price.is_finite()
                or wholesale_unit_price <= 0
            ):
                raise ValueError(
                    f"Row {row_number}: Wholesale unit price must be positive"
                )

            def optional_decimal(field):
                value = get_value(field)

                if not value:
                    return None

                amount = Decimal(value)

                if not amount.is_finite() or amount < 0:
                    raise ValueError(
                        f"Row {row_number}: Invalid value for {field}"
                    )

                return amount

            def optional_integer(field, default):
                value = get_value(field)

                if not value:
                    return default

                number = int(value)

                if number < 0:
                    raise ValueError(
                        f"Row {row_number}: {field} cannot be negative"
                    )

                return number

            products_to_create.append(
                Product(
                    sku=sku,
                    name=name,
                    brand=get_value("brand") or None,
                    category=get_value("category") or None,
                    pack_size=get_value("pack_size") or None,
                    units_per_carton=optional_integer(
                        "units_per_carton", 1
                    ),
                    wholesale_unit_price=wholesale_unit_price,
                    wholesale_carton_price=optional_decimal(
                        "wholesale_carton_price"
                    ),
                    retail_price=optional_decimal("retail_price"),
                    available_units=optional_integer(
                        "available_units", 0
                    ),
                )
            )

    except (ValueError, InvalidOperation) as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid CSV data: {exc}",
        )

    if not products_to_create:
        raise HTTPException(
            status_code=400,
            detail="CSV contains no product records",
        )

    existing_skus = set(
        db.scalars(
            select(Product.sku).where(
                Product.sku.in_(seen_skus)
            )
        ).all()
    )

    if existing_skus:
        raise HTTPException(
            status_code=409,
            detail=(
                f"These SKUs already exist: "
                f"{', '.join(sorted(existing_skus))}"
            ),
        )

    try:
        db.add_all(products_to_create)
        db.commit()

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Failed to import products",
        )

    return {
        "message": "Products imported successfully",
        "imported_count": len(products_to_create),
    }
