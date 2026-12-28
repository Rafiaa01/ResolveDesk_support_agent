from src.services.refund_service import request_refund
from src.services.repair_service import request_repair
from src.store.pending_action_storage import (
    get_pending_action,
    update_pending_action_status,
)


def execute_customer_action(
    action_id: str,
    authenticated_customer_id: str,
) -> dict:
    """Execute a customer-confirmed refund or repair action."""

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

    if action.get("status") != "confirmed":
        return {"status": "INVALID_STATUS"}

    action_type = action.get("action_type")
    details = action.get("details")

    if not isinstance(details, dict):
        return {"status": "INVALID_DETAILS"}

    order_id = action.get("order_id")

    if action_type == "refund":
        claim_type = details.get("claim_type")
        quantity = details.get("quantity")
        item_condition = details.get("item_condition")

        if (
            not claim_type
            or not isinstance(quantity, int)
            or isinstance(quantity, bool)
            or quantity <= 0
        ):
            return {"status": "INVALID_DETAILS"}

        if item_condition is not None and item_condition not in {
            "opened",
            "unopened",
        }:
            return {"status": "INVALID_DETAILS"}

    elif action_type == "repair":
        claim_type = details.get("claim_type")

        if not claim_type:
            return {"status": "INVALID_DETAILS"}

    else:
        return {"status": "INVALID_ACTION_TYPE"}

    claim_result = update_pending_action_status(
        action_id=action_id,
        expected_status="confirmed",
        new_status="executing",
    )

    if claim_result["status"] != "UPDATED":
        return {"status": "INVALID_STATUS"}

    try:
        if action_type == "refund":
            result = request_refund(
                order_id=order_id,
                customer_id=authenticated_customer_id,
                claim_type=claim_type,
                quantity=quantity,
                request_id=action_id,
                confirmed=True,
                customer_choice=details.get("customer_choice"),
                item_condition=item_condition,
            )
        else:
            result = request_repair(
                order_id=order_id,
                customer_id=authenticated_customer_id,
                claim_type=claim_type,
                request_id=action_id,
                confirmed=True,
                customer_choice=details.get("customer_choice"),
                defect_cause=details.get("defect_cause"),
            )

    except Exception:  # noqa: BLE001
        update_pending_action_status(
            action_id=action_id,
            expected_status="executing",
            new_status="cancelled",
        )
        return {"status": "EXECUTION_ERROR"}

    result_status = result.get("status")

    if result_status in {"CREATED", "DUPLICATE_REQUEST"}:
        new_status = "executed"
    else:
        new_status = "cancelled"

    update_result = update_pending_action_status(
        action_id=action_id,
        expected_status="executing",
        new_status=new_status,
    )

    if update_result["status"] != "UPDATED":
        return {
            "status": "EXECUTION_REQUIRES_REVIEW",
            "result": result,
        }

    if result_status in {"CREATED", "DUPLICATE_REQUEST"}:
        return {
            "status": "EXECUTED",
            "result": result,
        }

    if result_status == "UNIT_ALREADY_CLAIMED":
        return {
            "status": "UNIT_ALREADY_CLAIMED",
            "message": (
                "This order unit already has an active claim. "
                "No additional refund was created."
            ),
            "result": result,
        }

    return {
        "status": "EXECUTION_REJECTED",
        "result": result,
    }