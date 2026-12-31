"""Turn a customer message into typed fields. The model reads; code decides."""

import json
import re
from typing import Literal

from agents import Agent
from pydantic import BaseModel

from src.prompts.understand_chat import CHOICES, PROMPT
from src.rag.llm import run_agent


class Fields(BaseModel):
    """The structured output of the Understand agent."""

    intent: Literal[
        "list_orders",
        "order_status",
        "refund_status",
        "warranty",
        "claim",
        "policy_question",
    ]
    order_id: str | None
    claim_type: Literal["change_of_mind", "defect", "transit_damage", "warranty"] | None
    quantity: int | None
    remedy: Literal["refund", "repair"] | None
    item_condition: Literal["opened", "unopened"] | None
    fault_cause: Literal["drop_damage", "limescale", "commercial_use"] | None
    english_query: str


understand_agent = Agent(name="Understand", instructions=PROMPT, output_type=Fields)


def understand_message(
    message: str,
    history: list[dict] | None = None,
    orders: list[dict] | None = None,
) -> dict:
    """Return validated fields. Raises if the model call fails."""
    payload = {
        "orders": orders or [],
        "history": [
            {"role": m.get("role"), "text": m.get("content")} for m in (history or [])[-6:]
        ],
        "message": message,
    }
    fields = run_agent(understand_agent, json.dumps(payload, ensure_ascii=False))
    return clean(fields, message)


def clean(data: dict, message: str) -> dict:
    """Never trust model output: keep only allowed values."""
    fields = {
        name: data.get(name) if data.get(name) in allowed else None
        for name, allowed in CHOICES.items()
    }
    fields["intent"] = fields["intent"] or "policy_question"

    # An order number typed by the customer wins over the model's reading.
    typed = re.search(r"\bO-\d{4}\b", message, re.IGNORECASE)
    order_id = typed.group(0) if typed else data.get("order_id")
    fields["order_id"] = order_id.upper() if isinstance(order_id, str) else None

    quantity = data.get("quantity")
    fields["quantity"] = quantity if type(quantity) is int and quantity > 0 else None
    fields["english_query"] = data.get("english_query") or message
    return fields
