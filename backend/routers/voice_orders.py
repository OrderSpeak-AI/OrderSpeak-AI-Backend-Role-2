
import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database.connection import get_db
from schemas.voice_order import (
    VoiceOrderExtractRequest,
    VoiceOrderProcessRequest,
)
from services.order_extraction_service import OrderExtractionService
from services.voice_order_service import VoiceOrderService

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
    # 1. Extract product mentions using Groq.
    try:
        extraction = OrderExtractionService.extract_order(
            request.transcript
        )
    except Exception:
        logger.exception("Groq order extraction failed")
        raise HTTPException(
            status_code=502,
            detail="Order extraction service is temporarily unavailable.",
        )

    items = extraction.get("items", [])

    # 2. Check whether clarification is required.
    if extraction.get("clarification_needed") or not items:
        return {
            "status": "clarification_needed",
            "clarification_question": (
                extraction.get("clarification_question")
                or "Please clarify which products you want to order."
            ),
            "extracted_items": items,
        }

    resolved_items = []
    unresolved_items = []

    # 3. Resolve every extracted product against the database.
    for item in items:
        mentioned_name = item.get("mentioned_name")
        quantity = item.get("quantity")
        unit = item.get("unit")
        brand = item.get("brand")
        pack_size = item.get("pack_size")

        # Check essential information.
        if (
            not mentioned_name
            or quantity is None
            or quantity <= 0
            or quantity > 1000
            or unit not in ("unit", "carton")
        ):
            unresolved_items.append({
                "mentioned_name": mentioned_name,
                "brand": brand,
                "pack_size": pack_size,
                "quantity": quantity,
                "unit": unit,
                "reason": (
                    "Quantity must be between 1 and 1000, "
                    "and unit must be 'unit' or 'carton'."
                ),
            })
            continue

        # Search the actual product database.
        candidates = VoiceOrderService.search_product_candidates(
            db=db,
            mentioned_name=mentioned_name,
            brand=brand,
            pack_size=pack_size,
        )

        # No matching product.
        if not candidates:
            unresolved_items.append({
                "mentioned_name": mentioned_name,
                "reason": "No matching active product was found.",
            })
            continue

        # Narrow candidates using explicit brand and pack size.
        normalized_brand = VoiceOrderService.normalize(brand)
        normalized_pack_size = VoiceOrderService.normalize(pack_size)

        if normalized_brand:
            candidates = [
                product
                for product in candidates
                if VoiceOrderService.normalize(product.brand)
                == normalized_brand
            ]

        if normalized_pack_size:
            candidates = [
                product
                for product in candidates
                if VoiceOrderService.normalize(product.pack_size)
                == normalized_pack_size
            ]

        # Exactly one candidate must remain.
        if len(candidates) != 1:
            unresolved_items.append({
                "mentioned_name": mentioned_name,
                "reason": (
                    "No matching product after applying brand and pack "
                    "size."
                    if not candidates
                    else "Multiple matching products found."
                ),
                "matches": [
                    {
                        "id": str(product.id),
                        "name": product.name,
                        "brand": product.brand,
                        "pack_size": product.pack_size,
                    }
                    for product in candidates
                ],
            })
            continue

        product = candidates[0]

        # Use actual database product information, not Groq's guess.
        resolved_items.append({
            "product_name": product.name,
            "brand": product.brand,
            "pack_size": product.pack_size,
            "quantity": quantity,
            "unit": unit,
        })

    # 4. Do not create a partial order if any item is unresolved.
    if unresolved_items:
        return {
            "status": "clarification_needed",
            "clarification_question": (
                "Please clarify the following product details "
                "before I create your order."
            ),
            "unresolved_items": unresolved_items,
            "resolved_items": resolved_items,
        }

    # 5. Build the existing order-processing request.
    try:
        process_request = VoiceOrderProcessRequest.model_validate({
            "retailer_id": request.retailer_id,
            "conversation_id": request.conversation_id,
            "transcript": request.transcript,
            "items": resolved_items,
        })
    except Exception as exc:
        logger.exception("Extracted order validation failed")
        raise HTTPException(
            status_code=422,
            detail="Extracted order contains invalid product or quantity information.",
        )

    # 6. Create one draft order using existing backend logic.
    return VoiceOrderService.process_order(db, process_request)
