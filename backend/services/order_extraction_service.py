
import json
import os

from dotenv import load_dotenv
from groq import Groq
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal


load_dotenv()


class ExtractedOrderItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product_name: str | None = None
    brand: str | None = None
    pack_size: str | None = None
    quantity: int | None = Field(default=None, gt=0)
    unit: Literal["unit", "carton"] | None = None


class ExtractedOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ExtractedOrderItem]
    clarification_needed: bool = False
    clarification_question: str | None = None


class OrderExtractionService:

    @staticmethod
    def extract_order(transcript: str, products: list) -> dict:
        api_key = os.getenv("GROQ_API_KEY")
        model = os.getenv("GROQ_CHAT_MODEL")

        if not api_key:
            raise ValueError("GROQ_API_KEY is not configured")

        if not model:
            raise ValueError("GROQ_CHAT_MODEL is not configured")

        client = Groq(api_key=api_key)

        # Give the model actual database products to avoid invented names.
        catalog = [
            {
                "name": product.name,
                "brand": product.brand,
                "pack_size": product.pack_size,
            }
            for product in products
        ]

        prompt = f"""
You extract wholesale order details from retailer messages.

TRANSCRIPT:
{transcript}

AVAILABLE DATABASE PRODUCTS:
{json.dumps(catalog, ensure_ascii=False)}

RULES:
1. Identify every product the retailer wants to order.
2. Select product_name, brand and pack_size from the available database products.
3. Never invent a product or database product name.
4. Extract the requested quantity and unit.
5. Use only "unit" or "carton" for unit.
6. Do not guess missing or unclear quantities, brands, pack sizes or products.
7. If essential details are unclear, set clarification_needed to true
   and provide a short clarification_question.
8. Return only valid JSON in this exact structure:

{{
  "items": [
    {{
      "product_name": "exact database product name",
      "brand": "brand",
      "pack_size": "pack size",
      "quantity": 2,
      "unit": "carton"
    }}
  ],
  "clarification_needed": false,
  "clarification_question": null
}}
"""

        response = client.chat.completions.create(
            model=model,
            messages=[
                {
                    "role": "system",
                    "content": "You are a precise order extraction assistant. Return valid JSON only.",
                },
                {"role": "user", "content": prompt},
            ],
            temperature=0,
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content

        if not content:
            raise ValueError("Groq returned an empty response")

        extracted = ExtractedOrder.model_validate_json(content)

        return extracted.model_dump()
