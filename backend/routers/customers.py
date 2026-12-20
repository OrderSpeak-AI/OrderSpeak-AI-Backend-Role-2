
# from uuid import UUID

# from fastapi import APIRouter, Depends, HTTPException, Query
# from sqlalchemy import or_, select
# from sqlalchemy.orm import Session

# from database.connection import get_db
# from models.profile import Profile
# from schemas.customer import CustomerResponse

# router = APIRouter(prefix="/api/customers", tags=["Customers"])


# @router.get("/", response_model=list[CustomerResponse])
# def get_customers(
#     search: str | None = Query(default=None, description="Search retailers"),
#     skip: int = Query(default=0, ge=0),
#     limit: int = Query(default=50, ge=1, le=100),
#     db: Session = Depends(get_db),
# ):
#     statement = select(Profile).where(Profile.role == "retailer")

#     if search and search.strip():
#         search_term = f"%{search.strip()}%"
#         statement = statement.where(
#             or_(
#                 Profile.name.ilike(search_term),
#                 Profile.shop_name.ilike(search_term),
#             )
#         )

#     statement = (
#         statement
#         .order_by(Profile.name, Profile.id)
#         .offset(skip)
#         .limit(limit)
#     )

#     return db.scalars(statement).all()


# @router.get("/{customer_id}", response_model=CustomerResponse)
# def get_customer(
#     customer_id: UUID,
#     db: Session = Depends(get_db),
# ):
#     statement = select(Profile).where(
#         Profile.id == customer_id,
#         Profile.role == "retailer",
#     )

#     customer = db.scalar(statement)

#     if customer is None:
#         raise HTTPException(
#             status_code=404,
#             detail="Customer not found",
#         )

#     return customer

from uuid import UUID
from math import ceil

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from database.connection import get_db
from models.profile import Profile
from schemas.customer import CustomerResponse

router = APIRouter(prefix="/api/customers", tags=["Customers"])


@router.get("/")
def get_customers(
    search: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=10, ge=1, le=100, alias="pageSize"),
    db: Session = Depends(get_db),
):
    statement = select(Profile).where(Profile.role == "retailer")

    count_statement = select(func.count(Profile.id)).where(
        Profile.role == "retailer"
    )

    if search and search.strip():
        search_term = f"%{search.strip()}%"

        filters = or_(
            Profile.name.ilike(search_term),
            Profile.shop_name.ilike(search_term),
        )

        statement = statement.where(filters)
        count_statement = count_statement.where(filters)

    total = db.scalar(count_statement) or 0

    customers = db.scalars(
        statement
        .order_by(Profile.name, Profile.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "total_pages": ceil(total / page_size) if total else 0,
        "items": [
            {
                "id": customer.id,
                "role": customer.role,
                "name": customer.name,
                "shop_name": customer.shop_name,
                "created_at": customer.created_at,
                "updated_at": customer.updated_at,
            }
            for customer in customers
        ],
    }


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

