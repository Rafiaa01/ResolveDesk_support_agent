import json
from datetime import datetime, timezone

from filelock import FileLock

from src.store.json_store import _atomic_write, _get_state_path

REFUND_APPROVAL_LIMIT_PKR = 15_000

INITIAL_REFUND_STATUSES = {
    "pending_approval",
    "paid",
}
ACTIVE_REFUND_STATUSES = {
    "pending_approval",
    "processing",
    "paid",
}


def create_refund(refund: dict) -> dict:
    """
    Atomically create a refund and reserve its units.

    Refund records, unit claims, and idempotency keys
    are persisted together in refunds.json.
    """

    required_fields = {
        "refund_id",
        "order_id",
        "unit_ids",
        "amount_pkr",
        "status",
        "created_at",
        "idempotency_key",
    }

    if not isinstance(refund, dict):
        raise ValueError("Refund must be a dictionary")  # noqa: TRY004

    if not required_fields.issubset(refund):
        raise ValueError("Refund is missing required fields")

    unit_ids = refund["unit_ids"]

    if not isinstance(unit_ids, list) or not unit_ids:
        raise ValueError("Refund must contain at least one unit")

    if len(unit_ids) != len(set(unit_ids)):
        raise ValueError("Duplicate units in refund request")

    if (
        not isinstance(refund["amount_pkr"], int)
        or isinstance(refund["amount_pkr"], bool)
        or refund["amount_pkr"] <= 0
    ):
        raise ValueError("Invalid refund amount")

    if refund["status"] not in INITIAL_REFUND_STATUSES:
        raise ValueError("Invalid initial refund status")

    file_path = _get_state_path("refunds.json")
    lock = FileLock(str(file_path) + ".lock")

    with lock:
        if file_path.exists():
            with file_path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        else:
            data = {
                "refunds": [],
                "unit_claims": {},
                "idempotency": {},
            }

        if not isinstance(data, dict):
            raise ValueError("Invalid refunds.json structure")  # noqa: TRY004

        if not all(
            isinstance(data.get(key), expected)
            for key, expected in {
                "refunds": list,
                "unit_claims": dict,
                "idempotency": dict,
            }.items()
        ):
            raise ValueError("Invalid refunds.json structure")

        idempotency_key = refund["idempotency_key"]

        # Prevent duplicate requests.
        existing_refund_id = data["idempotency"].get(idempotency_key)

        if existing_refund_id:
            for existing in data["refunds"]:
                if existing.get("refund_id") == existing_refund_id:
                    return {
                        "status": "DUPLICATE_REQUEST",
                        "refund": existing,
                    }

            raise ValueError("Broken idempotency record")

        # Prevent a unit from being claimed twice.
        for unit_id in unit_ids:
            if unit_id in data["unit_claims"]:
                raise ValueError(f"Unit already claimed: {unit_id}")

        # Include pending, processing, and paid refunds.
        existing_total = sum(
            existing["amount_pkr"]
            for existing in data["refunds"]
            if (
                existing.get("order_id") == refund["order_id"]
                and existing.get("status") in ACTIVE_REFUND_STATUSES
            )
        )

        cumulative_total = existing_total + refund["amount_pkr"]

        if cumulative_total > REFUND_APPROVAL_LIMIT_PKR:
            if refund["status"] != "pending_approval":
                raise ValueError(
                    "Manager approval is required for this refund"
                )
        elif refund["status"] == "pending_approval":
            raise ValueError(
                "Manager approval is not required for this refund"
            )

        # Save all related changes in one atomic write.
        saved_refund = dict(refund)
        saved_refund.pop("idempotency_key")

        data["refunds"].append(saved_refund)

        for unit_id in unit_ids:
            data["unit_claims"][unit_id] = refund["refund_id"]

        data["idempotency"][idempotency_key] = refund["refund_id"]

        _atomic_write(file_path, data)

        return {
            "status": "CREATED",
            "refund": saved_refund,
        }

def reject_refund(refund_id: str, manager_id: str) -> dict:
    """
    Reject a pending refund, record the manager audit details,
    and release reserved units in one atomic write.
    """

    if not isinstance(refund_id, str) or not refund_id.strip():
        raise ValueError("Invalid refund ID")

    if not isinstance(manager_id, str) or not manager_id.strip():
        raise ValueError("Invalid manager ID")

    refund_id = refund_id.strip()
    manager_id = manager_id.strip()

    file_path = _get_state_path("refunds.json")
    lock = FileLock(str(file_path) + ".lock")

    with lock:
        if not file_path.exists():
            raise ValueError("Refund not found")

        with file_path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict):
            raise ValueError("Invalid refunds.json structure")

        if not all(
            isinstance(data.get(key), expected)
            for key, expected in {
                "refunds": list,
                "unit_claims": dict,
                "idempotency": dict,
            }.items()
        ):
            raise ValueError("Invalid refunds.json structure")

        refund = next(
            (
                item for item in data["refunds"]
                if item.get("refund_id") == refund_id
            ),
            None,
        )

        if refund is None:
            return {"status": "NOT_FOUND"}

        if refund.get("status") == "rejected":
            return {
                "status": "ALREADY_REJECTED",
                "refund": refund,
            }

        if refund.get("status") != "pending_approval":
            return {
                "status": "INVALID_STATUS",
                "refund": refund,
            }

        # Release only units reserved by this refund.
        for unit_id in refund.get("unit_ids", []):
            if data["unit_claims"].get(unit_id) == refund_id:
                del data["unit_claims"][unit_id]

        refund["status"] = "rejected"
        refund["rejected_by"] = manager_id
        refund["rejected_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        # Save rejection, audit details, and released units together.
        _atomic_write(file_path, data)

        return {
            "status": "REJECTED",
            "refund": refund,
        }


def approve_refund(refund_id: str, manager_id: str) -> dict:
    """
    Approve a pending refund and record manager audit details
    without releasing its reserved units.
    """

    if not isinstance(refund_id, str) or not refund_id.strip():
        raise ValueError("Invalid refund ID")

    if not isinstance(manager_id, str) or not manager_id.strip():
        raise ValueError("Invalid manager ID")

    refund_id = refund_id.strip()
    manager_id = manager_id.strip()

    file_path = _get_state_path("refunds.json")
    lock = FileLock(str(file_path) + ".lock")

    with lock:
        if not file_path.exists():
            raise ValueError("Refund not found")

        with file_path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict):
            raise ValueError("Invalid refunds.json structure")

        if not all(
            isinstance(data.get(key), expected)
            for key, expected in {
                "refunds": list,
                "unit_claims": dict,
                "idempotency": dict,
            }.items()
        ):
            raise ValueError("Invalid refunds.json structure")

        refund = next(
            (
                item for item in data["refunds"]
                if item.get("refund_id") == refund_id
            ),
            None,
        )

        if refund is None:
            return {"status": "NOT_FOUND"}

        if refund.get("status") in {"paid", "processing"}:
            return {
                "status": "ALREADY_APPROVED",
                "refund": refund,
            }

        if refund.get("status") != "pending_approval":
            return {
                "status": "INVALID_STATUS",
                "refund": refund,
            }

        for unit_id in refund.get("unit_ids", []):
            if data["unit_claims"].get(unit_id) != refund_id:
                raise ValueError(
                    f"Refund unit reservation is invalid: {unit_id}"
                )

        refund["status"] = "paid"
        refund["approved_by"] = manager_id
        refund["approved_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        _atomic_write(file_path, data)

        return {
            "status": "APPROVED",
            "refund": refund,
        }