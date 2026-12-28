from datetime import UTC, datetime
from uuid import uuid4

from src.policy.engine import ClaimType, Remedy, evaluate_claim
from src.services.order_services import get_order
from src.store.json_store import read_json
from src.store.repair_store import create_repair_ticket


def request_repair(
    order_id: str,
    customer_id: str,
    claim_type: str,
    request_id: str,
    confirmed: bool = False,
    customer_choice: str | None = None,
    defect_cause: str | None = None,
) -> dict:
    """Validate repair eligibility and create a repair ticket."""

    # 1. Require explicit customer confirmation.
    if confirmed is not True:
        return {"status": "CONFIRMATION_REQUIRED"}

    # 2. Validate input.
    if not isinstance(order_id, str) or not order_id.strip():
        return {"status": "INVALID_ORDER"}

    if not isinstance(customer_id, str) or not customer_id.strip():
        return {"status": "UNAUTHORIZED"}

    if not isinstance(request_id, str) or not request_id.strip():
        return {"status": "INVALID_REQUEST_ID"}

    try:
        selected_claim_type = ClaimType(claim_type)
    except (ValueError, TypeError):
        return {"status": "INVALID_CLAIM_TYPE"}

    # 3. Retrieve the customer's order.
    order = get_order(order_id, customer_id)

    if order is None:
        return {"status": "NOT_FOUND"}

    # 4. Retrieve product using the order's trusted SKU.
    products = read_json("products.json", default=[])

    if not isinstance(products, list):
        return {"status": "INVALID_PRODUCT_DATA"}

    product = next(
        (
            item
            for item in products
            if isinstance(item, dict) and item.get("sku") == order.get("sku")
        ),
        None,
    )

    if product is None:
        return {"status": "PRODUCT_NOT_FOUND"}

    # 5. Evaluate repair eligibility.
    decision = evaluate_claim(
        order=order,
        product=product,
        claim_type=selected_claim_type,
        customer_choice=customer_choice,
        defect_cause=defect_cause,
    )

    if not decision.eligible:
        return {
            "status": "NOT_ELIGIBLE",
            "reason": decision.reason,
        }

    if decision.remedy != Remedy.REPAIR:
        return {
            "status": "OTHER_REMEDY_REQUIRED",
            "remedy": decision.remedy.value,
            "reason": decision.reason,
            "requires_customer_choice": decision.requires_customer_choice,
        }

    # 6. Create the repair ticket.
    ticket = {
        "ticket_id": f"REP-{uuid4().hex[:12].upper()}",
        "request_id": request_id,
        "order_id": order_id,
        "customer_id": customer_id,
        "sku": order["sku"],
        "reason": decision.reason,
        "status": "open",
        "created_at": datetime.now(UTC).isoformat(),
    }

    try:
        result = create_repair_ticket(ticket)
    except ValueError as error:
        return {
            "status": "REPAIR_REJECTED",
            "message": str(error),
        }

    return result
