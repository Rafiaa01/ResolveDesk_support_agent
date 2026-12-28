
import re

ORDER_ID_PATTERN = re.compile(r"^O-\d{4}$")
REFUND_ID_PATTERN = re.compile(r"^REF-[A-F0-9]{12}$")

VALID_CLAIM_TYPES = {
    "change_of_mind",
    "defect",
    "transit_damage",
    "warranty",
}

SAFE_ORDER_FIELDS = {
    "order_id",
    "sku",
    "quantity",
    "status",
    "delivered_on",
    "expected_on",
    "final_sale",
    "delivery_fee_pkr",
}

SAFE_REFUND_FIELDS = {
    "refund_id",
    "order_id",
    "unit_ids",
    "quantity",
    "amount_pkr",
    "claim_type",
    "status",
    "reason",
    "created_at",
}

VALID_REFUND_STATUSES = {
    "pending_approval",
    "processing",
    "paid",
    "rejected",
}


# -------------------------
# Input guardrails
# -------------------------

def validate_order_id(order_id: str) -> bool:
    """Validate the format of an order ID."""

    return (
        isinstance(order_id, str)
        and ORDER_ID_PATTERN.fullmatch(order_id) is not None
    )


def validate_refund_id(refund_id: str) -> bool:
    """Validate the format of a refund ID."""

    return (
        isinstance(refund_id, str)
        and REFUND_ID_PATTERN.fullmatch(refund_id) is not None
    )


def validate_quantity(quantity: int) -> bool:
    """Accept only positive integer quantities."""

    return (
        isinstance(quantity, int)
        and not isinstance(quantity, bool)
        and 1 <= quantity <= 100
    )


def validate_claim_type(claim_type: str) -> bool:
    """Accept only supported claim types."""

    return (
        isinstance(claim_type, str)
        and claim_type in VALID_CLAIM_TYPES
    )


def validate_confirmation(confirmed: bool) -> bool:
    """Require an explicit boolean confirmation."""

    return confirmed is True


# -------------------------
# Order output guardrails
# -------------------------

def sanitize_order(order: dict) -> dict:
    """Return only approved order fields."""

    if not isinstance(order, dict):
        raise ValueError("Invalid order data")  # noqa: TRY004

    return {
        field: order[field]
        for field in SAFE_ORDER_FIELDS
        if field in order
    }


def sanitize_orders(orders: list) -> list:
    """Sanitize a collection of orders."""

    if not isinstance(orders, list):
        raise ValueError("Invalid orders data")  # noqa: TRY004

    return [
        sanitize_order(order)
        for order in orders
    ]


# -------------------------
# Refund output guardrails
# -------------------------

def sanitize_refund(refund: dict) -> dict:
    """Return only approved refund fields."""

    if not isinstance(refund, dict):
        raise ValueError("Invalid refund data")  # noqa: TRY004

    required_fields = {
        "refund_id",
        "order_id",
        "unit_ids",
        "quantity",
        "amount_pkr",
        "status",
    }

    if not required_fields.issubset(refund):
        raise ValueError("Incomplete refund data")

    if not validate_refund_id(refund["refund_id"]):
        raise ValueError("Invalid refund ID in output")

    if not validate_order_id(refund["order_id"]):
        raise ValueError("Invalid order ID in refund output")

    if not validate_quantity(refund["quantity"]):
        raise ValueError("Invalid refund quantity")

    if (
        not isinstance(refund["amount_pkr"], int)
        or isinstance(refund["amount_pkr"], bool)
        or refund["amount_pkr"] <= 0
    ):
        raise ValueError("Invalid refund amount")

    if refund["status"] not in VALID_REFUND_STATUSES:
        raise ValueError("Invalid refund status")

    unit_ids = refund["unit_ids"]

    if (
        not isinstance(unit_ids, list)
        or len(unit_ids) != refund["quantity"]
        or not all(
            isinstance(unit_id, str)
            and unit_id.startswith(f"{refund['order_id']}-U")
            for unit_id in unit_ids
        )
        or len(unit_ids) != len(set(unit_ids))
    ):
        raise ValueError("Invalid refund unit IDs")

    return {
        field: refund[field]
        for field in SAFE_REFUND_FIELDS
        if field in refund
    }


# -------------------------
# Standard error response
# -------------------------

def error_response(status: str) -> dict:
    """Return a consistent structured error response."""

    return {
        "status": status,
    }
