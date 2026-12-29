"""Photos that passed the checks for one customer's order."""

from datetime import datetime, timezone

from src.store.json_store import append_json, read_json

FILENAME = "photo_checks.json"


def has_verified_photo(customer_id: str, order_id: str) -> bool:
    return any(
        check.get("customer_id") == customer_id and check.get("order_id") == order_id
        for check in read_json(FILENAME, default=[])
    )


def record_verified_photo(customer_id: str, order_id: str) -> None:
    """Only call this after code has checked the photo against the order."""
    if has_verified_photo(customer_id, order_id):
        return

    append_json(
        FILENAME,
        {
            "customer_id": customer_id,
            "order_id": order_id,
            "created_at": datetime.now(timezone.utc).isoformat(),  # noqa: UP017
        },
    )
