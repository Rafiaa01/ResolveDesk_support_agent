
from datetime import datetime, timezone
from uuid import uuid4

from src.store.json_store import append_json


def create_escalation(
    customer_id: str,
    category: str,
    customer_message: str,
    order_id: str | None = None,
) -> dict:
    """
    Create and persist a safety escalation record.
    """

    escalation = {
        "escalation_id": f"ESC-{uuid4().hex[:12].upper()}",
        "customer_id": customer_id,
        "order_id": order_id,
        "category": category,
        "customer_message": customer_message,
        "status": "open",
        "assigned_to": None,
        "created_at": datetime.now(timezone.utc).isoformat(),  # noqa: UP017
        "resolved_at": None,
    }

    append_json("escalations.json", escalation)

    return escalation
