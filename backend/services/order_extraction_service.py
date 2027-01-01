import os
from typing import Literal

from dotenv import load_dotenv
from groq import Groq
from pydantic import BaseModel, ConfigDict, Field


load_dotenv()


class ExtractedOrderItem(BaseModel):
    model_config = ConfigDict(extra="forbid")

    mentioned_name: str = Field(min_length=1, max_length=255)
    brand: str | None = Field(default=None, max_length=100)
    pack_size: str | None = Field(default=None, max_length=100)
    quantity: int | None = Field(default=None, strict=True, ge=1, le=1000)
    unit: Literal["unit", "carton"] | None = None


class ExtractedOrder(BaseModel):
    model_config = ConfigDict(extra="forbid")

    items: list[ExtractedOrderItem]
    clarification_needed: bool = False
    clarification_question: str | None = None


class OrderExtractionService:
    @staticmethod
    def extract_order(transcript: str) -> dict:
        api_key = os.getenv("GROQ_API_KEY")
        model = os.getenv("GROQ_CHAT_MODEL")

        if not api_key:
            raise ValueError("GROQ_API_KEY is not configured")

        if not model:
            raise ValueError("GROQ_CHAT_MODEL is not configured")

        client = Groq(api_key=api_key, timeout=20, max_retries=0)

        prompt = f"""
Extract all products requested by the retailer.

RETAILER MESSAGE:
{transcript}

RULES:
1. Extract EVERY distinct product requested in the message.
2. Return one item for each product.
3. Extract the product name exactly as mentioned by the retailer.
4. Extract brand and pack size only when explicitly stated.
5. Extract the quantity and whether it is requested in units or cartons.
6. Use only "unit" or "carton" for unit.
7. Never invent product names, brands, pack sizes or quantities.
8. If quantity or unit is unclear, return null for that field.
9. If the message contains no identifiable product, return an empty items array.
10. Do not combine different products into one item.
11. If essential information is unclear, set clarification_needed to true
    and provide a short clarification_question.
12. Do not add explanations outside the JSON.

Return JSON in this structure:

{{
    "items": [
        {{
            "mentioned_name": "product name from retailer message",
            "brand": "brand or null",
            "pack_size": "pack size or null",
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
                    "content": (
                        "You are a precise wholesale order extraction "
                        "assistant. Extract all requested products. "
                        "Return valid JSON only."
                    ),
                },
                {
                    "role": "user",
                    "content": prompt,
                },
            ],
            temperature=0,
            response_format={"type": "json_object"},
        )

        content = response.choices[0].message.content

        if not content:
            raise ValueError("Groq returned an empty response")

        extracted = ExtractedOrder.model_validate_json(content)

        return extracted.model_dump()
