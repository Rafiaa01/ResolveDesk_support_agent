from datetime import UTC, datetime
from uuid import uuid4

from src.policy.engine import ClaimType, Remedy, evaluate_claim
from src.services.order_services import get_order
from src.store.json_store import read_json
from src.store.photo_store import has_verified_photo
from src.store.refund_store import create_refund

REFUND_APPROVAL_LIMIT_PKR = 15_000

ACTIVE_REFUND_STATUSES = {
    "pending_approval",
    "processing",
    "paid",
}


def _format_refund_result(result: dict, fallback: dict | None = None) -> dict:
    """Return a consistent response for a created or duplicate refund."""

    saved_refund = result.get("refund", {})
    fallback = fallback or {}

    return {
        **result,
        "manager_approval_required": (saved_refund.get("status") == "pending_approval"),
        "amount_pkr": saved_refund.get(
            "amount_pkr",
            fallback.get("amount_pkr"),
        ),
        "quantity": saved_refund.get(
            "quantity",
            fallback.get("quantity"),
        ),
        "unit_ids": saved_refund.get(
            "unit_ids",
            fallback.get("unit_ids", []),
        ),
    }


def request_refund(
    order_id: str,
    customer_id: str,
    claim_type: str,
    quantity: int,
    request_id: str,
    confirmed: bool = False,
    item_condition: str | None = None,
    customer_choice: str | None = None,
    photo_verified: bool = False,
    defect_cause: str | None = None,
) -> dict:
    """
    Validate a customer's refund request and create a refund.

    Customer identity and request ID are supplied internally
    by the authenticated backend, never by the model.
    """

    # 1. Require explicit customer confirmation.
    if confirmed is not True:
        return {
            "status": "CONFIRMATION_REQUIRED",
            "message": "Customer confirmation is required before requesting a refund.",
        }

    # 2. Validate basic input.
    if not isinstance(request_id, str) or not request_id.strip():
        return {"status": "INVALID_REQUEST_ID"}

    if not isinstance(order_id, str) or not order_id.strip():
        return {"status": "INVALID_ORDER"}

    if not isinstance(customer_id, str) or not customer_id.strip():
        return {"status": "UNAUTHORIZED"}

    if not isinstance(quantity, int) or isinstance(quantity, bool) or quantity <= 0:
        return {"status": "INVALID_QUANTITY"}

    try:
        selected_claim_type = ClaimType(claim_type)
    except (ValueError, TypeError):
        return {"status": "INVALID_CLAIM_TYPE"}

    # 3. Retrieve an order belonging to this customer.
    order = get_order(order_id, customer_id)

    if order is None:
        return {"status": "NOT_FOUND"}

    order_quantity = order.get("quantity")

    if (
        not isinstance(order_quantity, int)
        or isinstance(order_quantity, bool)
        or order_quantity <= 0
    ):
        return {"status": "INVALID_ORDER_QUANTITY"}

    if quantity > order_quantity:
        return {
            "status": "INVALID_QUANTITY",
            "message": "Requested quantity exceeds the original order quantity.",
        }

    # 4. Find the product using the order SKU.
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

    unit_price = product.get("price_pkr")

    if not isinstance(unit_price, int) or isinstance(unit_price, bool) or unit_price <= 0:
        return {"status": "INVALID_PRODUCT_PRICE"}

    # 5. Evaluate the claim using deterministic policy rules.
    decision = evaluate_claim(
        order=order,
        product=product,
        claim_type=selected_claim_type,
        item_condition=item_condition,
        customer_choice=customer_choice,
        # Read from our own store, so a caller cannot just claim it.
        photo_verified=photo_verified or has_verified_photo(customer_id, order_id),
        defect_cause=defect_cause,
    )

    if not decision.eligible:
        return {
            "status": "NOT_ELIGIBLE",
            "reason": decision.reason,
        }

    if decision.remedy != Remedy.REFUND:
        return {
            "status": "OTHER_REMEDY_REQUIRED",
            "remedy": decision.remedy.value,
            "reason": decision.reason,
            "requires_customer_choice": decision.requires_customer_choice,
        }

    # 6. Calculate refund using trusted product prices.
    # Delivery fees are deliberately excluded.
    amount_pkr = unit_price * quantity

    idempotency_key = f"refund:{request_id}"

    # 7. Read existing refund data.
    refund_data = read_json(
        "refunds.json",
        default={
            "refunds": [],
            "unit_claims": {},
            "idempotency": {},
        },
    )

    if not isinstance(refund_data, dict):
        return {"status": "INVALID_REFUND_DATA"}

    unit_claims = refund_data.get("unit_claims", {})
    existing_refunds = refund_data.get("refunds", [])
    idempotency = refund_data.get("idempotency", {})

    if (
        not isinstance(unit_claims, dict)
        or not isinstance(existing_refunds, list)
        or not isinstance(idempotency, dict)
    ):
        return {"status": "INVALID_REFUND_DATA"}

    # 8. Check idempotency BEFORE checking claimed units.
    existing_refund_id = idempotency.get(idempotency_key)

    if existing_refund_id is not None:
        existing_refund = next(
            (
                item
                for item in existing_refunds
                if isinstance(item, dict) and item.get("refund_id") == existing_refund_id
            ),
            None,
        )

        if existing_refund is None:
            return {"status": "INVALID_REFUND_DATA"}

        # A request ID cannot be reused for a different refund action.
        if (
            existing_refund.get("order_id") != order_id
            or existing_refund.get("quantity") != quantity
            or existing_refund.get("amount_pkr") != amount_pkr
            or existing_refund.get("claim_type") != selected_claim_type.value
        ):
            return {"status": "IDEMPOTENCY_CONFLICT"}

        return _format_refund_result(
            {
                "status": "DUPLICATE_REQUEST",
                "refund": existing_refund,
            }
        )

    # 9. Generate stable unit IDs and select unclaimed units.
    available_units = []

    for number in range(1, order_quantity + 1):
        unit_id = f"{order_id}-U{number}"

        if unit_id not in unit_claims:
            available_units.append(unit_id)

    if len(available_units) < quantity:
        return {
            "status": "UNIT_ALREADY_CLAIMED",
            "message": "Some requested units already have an active claim.",
        }

    selected_units = available_units[:quantity]

    # 10. Calculate cumulative refund total for this order.
    existing_total = sum(
        refund.get("amount_pkr", 0)
        for refund in existing_refunds
        if (
            isinstance(refund, dict)
            and refund.get("order_id") == order_id
            and refund.get("status") in ACTIVE_REFUND_STATUSES
        )
    )

    cumulative_total = existing_total + amount_pkr

    if cumulative_total > REFUND_APPROVAL_LIMIT_PKR:
        initial_status = "pending_approval"
    else:
        initial_status = "paid"

    # 11. Create refund record.
    refund_id = f"REF-{uuid4().hex[:12].upper()}"

    refund = {
        "refund_id": refund_id,
        "order_id": order_id,
        "unit_ids": selected_units,
        "quantity": quantity,
        "amount_pkr": amount_pkr,
        "claim_type": selected_claim_type.value,
        "status": initial_status,
        "reason": decision.reason,
        "created_at": datetime.now(UTC).isoformat(),
        "idempotency_key": idempotency_key,
    }

    try:
        result = create_refund(refund)
    except ValueError as error:
        return {
            "status": "REFUND_REJECTED",
            "message": str(error),
        }

    return _format_refund_result(
        result,
        fallback={
            "amount_pkr": amount_pkr,
            "quantity": quantity,
            "unit_ids": selected_units,
        },
    )
