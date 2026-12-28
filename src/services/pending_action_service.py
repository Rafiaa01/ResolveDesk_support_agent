
from datetime import UTC, datetime
from uuid import uuid4

from src.store.pending_action_storage import (
    create_pending_action,
    get_pending_action,
    update_pending_action_status,
)


def create_customer_action(
    customer_id: str,
    order_id: str,
    action_type: str,
    details: dict,
) -> dict:
    """Create an action that must be confirmed by the customer."""

    if not isinstance(customer_id, str) or not customer_id.strip():
        return {"status": "UNAUTHORIZED"}

    if not isinstance(order_id, str) or not order_id.strip():
        return {"status": "INVALID_ORDER"}

    if action_type not in {"refund", "repair"}:
        return {"status": "INVALID_ACTION_TYPE"}

    if not isinstance(details, dict):
        return {"status": "INVALID_DETAILS"}

    action = {
        "action_id": f"ACT-{uuid4().hex[:12].upper()}",
        "customer_id": customer_id,
        "order_id": order_id,
        "action_type": action_type,
        "details": details,
        "status": "awaiting_confirmation",
        "created_at": datetime.now(UTC).isoformat(),
    }

    try:
        return create_pending_action(action)
    except ValueError as error:
        return {
            "status": "ACTION_REJECTED",
            "message": str(error),
        }


def confirm_customer_action(
    action_id: str,
    authenticated_customer_id: str,
) -> dict:
    """Confirm an action belonging to the authenticated customer."""

    if not isinstance(action_id, str) or not action_id.strip():
        return {"status": "INVALID_ACTION_ID"}

    if (
        not isinstance(authenticated_customer_id, str)
        or not authenticated_customer_id.strip()
    ):
        return {"status": "UNAUTHORIZED"}

    action = get_pending_action(action_id)

    if action is None:
        return {"status": "NOT_FOUND"}

    if action.get("customer_id") != authenticated_customer_id:
        return {"status": "NOT_FOUND"}

    if action.get("status") != "awaiting_confirmation":
        return {"status": "INVALID_STATUS"}

    return update_pending_action_status(
        action_id=action_id,
        expected_status="awaiting_confirmation",
        new_status="confirmed",
    )


def cancel_customer_action(
    action_id: str,
    authenticated_customer_id: str,
) -> dict:
    """Cancel an action belonging to the customer before confirmation."""

    if not isinstance(action_id, str) or not action_id.strip():
        return {"status": "INVALID_ACTION_ID"}

    if (
        not isinstance(authenticated_customer_id, str)
        or not authenticated_customer_id.strip()
    ):
        return {"status": "UNAUTHORIZED"}

    action = get_pending_action(action_id)

    if action is None:
        return {"status": "NOT_FOUND"}

    if action.get("customer_id") != authenticated_customer_id:
        return {"status": "NOT_FOUND"}

    if action.get("status") != "awaiting_confirmation":
        return {"status": "INVALID_STATUS"}

    return update_pending_action_status(
        action_id=action_id,
        expected_status="awaiting_confirmation",
        new_status="cancelled",
    )
