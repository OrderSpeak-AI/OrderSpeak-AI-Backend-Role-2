
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from database.connection import get_db
from models.product import Product
from schemas.product import ProductResponse

router = APIRouter(
    prefix="/api/products",
    tags=["Products"],
)


@router.get("/", response_model=list[ProductResponse])
def get_products(
    search: str | None = Query(default=None, description="Search products"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    """Get active products, optionally filtered by a search term."""

    statement = select(Product).where(Product.active.is_(True))

    if search:
        search_term = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                Product.name.ilike(search_term),
                Product.brand.ilike(search_term),
                Product.sku.ilike(search_term),
                Product.category.ilike(search_term),
            )
        )

    statement = statement.order_by(Product.name).offset(skip).limit(limit)

    return db.scalars(statement).all()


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
