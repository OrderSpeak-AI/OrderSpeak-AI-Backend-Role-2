


from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from database.connection import get_db
from models.product import Product
from schemas.voice_order import (
    VoiceOrderExtractRequest,
    VoiceOrderProcessRequest,
)
from services.order_extraction_service import OrderExtractionService
from services.voice_order_service import VoiceOrderService

import logging

logger = logging.getLogger(__name__)
router = APIRouter(
    prefix="/api/voice-orders",
    tags=["Voice Orders"],
)


@router.post("/process")
def process_voice_order(
    request: VoiceOrderProcessRequest,
    db: Session = Depends(get_db),
):
    return VoiceOrderService.process_order(db, request)


@router.post("/extract-and-process")
def extract_and_process_voice_order(
    request: VoiceOrderExtractRequest,
    db: Session = Depends(get_db),
):
    # 1. Fetch actual active products from the database.
    products = db.scalars(
        select(Product).where(Product.active.is_(True))
    ).all()

    if not products:
        raise HTTPException(
            status_code=422,
            detail="No active products are available.",
        )

    # 2. Extract order details using Groq.
    try:
        extraction = OrderExtractionService.extract_order(
            request.transcript,
            products,
        )
    except Exception as exc:
        logger.exception("Groq order extraction failed")
        raise HTTPException(
            status_code=502,
            detail=f"Order extraction failed: {str(exc)}"
    )

    items = extraction.get("items", [])

    # 3. Ask for clarification instead of creating an incomplete order.
    incomplete = any(
        not item.get("product_name")
        or not item.get("quantity")
        or not item.get("unit")
        for item in items
    )

    if (
        extraction.get("clarification_needed")
        or not items
        or incomplete
    ):
        return {
            "status": "clarification_needed",
            "clarification_question": (
                extraction.get("clarification_question")
                or "Please clarify the product name, quantity, or unit."
            ),
            "extracted_items": items,
        }

    # 4. Convert extracted JSON into the existing request schema.
    process_request = VoiceOrderProcessRequest.model_validate({
        "retailer_id": request.retailer_id,
        "conversation_id": request.conversation_id,
        "transcript": request.transcript,
        "items": items,
    })

    # 5. Use existing backend matching, pricing and stock validation.
    return VoiceOrderService.process_order(db, process_request)
