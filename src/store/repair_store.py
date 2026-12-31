import json

from filelock import FileLock

from src.store.json_store import _atomic_write, _get_state_path

VALID_INITIAL_STATUSES = {
    "open",
}

ACTIVE_REFUND_STATUSES = {
    "pending_approval",
    "processing",
    "paid",
}


def create_repair_ticket(ticket: dict) -> dict:
    """Atomically create a repair ticket if no active refund exists."""

    required_fields = {
        "ticket_id",
        "request_id",
        "order_id",
        "customer_id",
        "sku",
        "reason",
        "status",
        "created_at",
    }

    if not isinstance(ticket, dict):
        raise ValueError("Repair ticket must be a dictionary")  # noqa: TRY004

    if not required_fields.issubset(ticket):
        raise ValueError("Repair ticket is missing required fields")

    for field in required_fields:
        if not isinstance(ticket[field], str) or not ticket[field].strip():
            raise ValueError(f"Invalid repair ticket field: {field}")

    if ticket["status"] not in VALID_INITIAL_STATUSES:
        raise ValueError("Invalid initial repair ticket status")

    # Both repair_store and refund_store must use this same lock.
    file_path = _get_state_path("repair_tickets.json")
    claim_lock_path = file_path.parent / "claim_registry.lock"
    claim_lock = FileLock(str(claim_lock_path))

    with claim_lock:
        # Prevent a repair when this order already has an active refund.
        refund_path = _get_state_path("refunds.json")

        if refund_path.exists():
            with refund_path.open("r", encoding="utf-8") as file:
                refund_data = json.load(file)

            if not isinstance(refund_data, dict) or not isinstance(
                refund_data.get("refunds"), list
            ):
                raise ValueError("Invalid refunds.json structure")  # noqa: TRY004

            active_refund = next(
                (
                    item
                    for item in refund_data["refunds"]
                    if isinstance(item, dict)
                    and item.get("order_id") == ticket["order_id"]
                    and item.get("status") in ACTIVE_REFUND_STATUSES
                ),
                None,
            )

            if active_refund is not None:
                return {
                    "status": "ALREADY_CLAIMED",
                    "reason": (
                        "This order already has an active refund. "
                        "A repair ticket cannot be created for the same order."
                    ),
                    "refund": active_refund,
                }

        lock = FileLock(str(file_path) + ".lock")

        with lock:
            if file_path.exists():
                with file_path.open("r", encoding="utf-8") as file:
                    data = json.load(file)
            else:
                data = {"tickets": []}

            if not isinstance(data, dict) or not isinstance(data.get("tickets"), list):
                raise ValueError("Invalid repair_tickets.json structure")  # noqa: TRY004

            # Prevent duplicate requests.
            existing_request = next(
                (
                    item
                    for item in data["tickets"]
                    if isinstance(item, dict) and item.get("request_id") == ticket["request_id"]
                ),
                None,
            )

            if existing_request is not None:
                return {
                    "status": "DUPLICATE_REQUEST",
                    "ticket": existing_request,
                }

            # Prevent duplicate ticket IDs.
            existing = next(
                (
                    item
                    for item in data["tickets"]
                    if isinstance(item, dict) and item.get("ticket_id") == ticket["ticket_id"]
                ),
                None,
            )

            if existing is not None:
                return {
                    "status": "DUPLICATE_REQUEST",
                    "ticket": existing,
                }

            # At most one open ticket per order.
            open_ticket = next(
                (
                    item
                    for item in data["tickets"]
                    if isinstance(item, dict)
                    and item.get("order_id") == ticket["order_id"]
                    and item.get("status") == "open"
                ),
                None,
            )

            if open_ticket is not None:
                return {
                    "status": "ALREADY_OPEN",
                    "reason": (
                        "There is already an open repair ticket for this order: "
                        f"{open_ticket.get('ticket_id')}."
                    ),
                    "ticket": open_ticket,
                }

            saved_ticket = dict(ticket)
            data["tickets"].append(saved_ticket)
            _atomic_write(file_path, data)

            return {
                "status": "CREATED",
                "ticket": saved_ticket,
            }
