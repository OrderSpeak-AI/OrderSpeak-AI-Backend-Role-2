
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from database.connection import get_db
from models.profile import Profile
from schemas.customer import CustomerResponse

router = APIRouter(prefix="/api/customers", tags=["Customers"])


@router.get("/", response_model=list[CustomerResponse])
def get_customers(
    search: str | None = Query(default=None, description="Search retailers"),
    skip: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=100),
    db: Session = Depends(get_db),
):
    statement = select(Profile).where(Profile.role == "retailer")

    if search and search.strip():
        search_term = f"%{search.strip()}%"
        statement = statement.where(
            or_(
                Profile.name.ilike(search_term),
                Profile.shop_name.ilike(search_term),
            )
        )

    statement = (
        statement
        .order_by(Profile.name, Profile.id)
        .offset(skip)
        .limit(limit)
    )

    return db.scalars(statement).all()


@router.get("/{customer_id}", response_model=CustomerResponse)
def get_customer(
    customer_id: UUID,
    db: Session = Depends(get_db),
):
    statement = select(Profile).where(
        Profile.id == customer_id,
        Profile.role == "retailer",
    )

    customer = db.scalar(statement)

    if customer is None:
        raise HTTPException(
            status_code=404,
            detail="Customer not found",
        )

    return customer
