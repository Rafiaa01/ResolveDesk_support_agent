import json

from filelock import FileLock

from src.store.json_store import _atomic_write, _get_state_path

VALID_ACTION_TYPES = {
    "refund",
    "repair",
}

VALID_ACTION_STATUSES = {
    "awaiting_confirmation",
    "confirmed",
    "executing",
    "executed",
    "cancelled",
}

def create_pending_action(action: dict) -> dict:
    """Create a pending action using an atomic JSON write."""

    required_fields = {
        "action_id",
        "customer_id",
        "order_id",
        "action_type",
        "details",
        "status",
        "created_at",
    }

    if not isinstance(action, dict):
        raise ValueError("Action must be a dictionary")  # noqa: TRY004

    if not required_fields.issubset(action):
        raise ValueError("Action is missing required fields")

    for field in (
        "action_id",
        "customer_id",
        "order_id",
        "created_at",
    ):
        if not isinstance(action[field], str) or not action[field].strip():
            raise ValueError(f"Invalid action field: {field}")

    if action["action_type"] not in VALID_ACTION_TYPES:
        raise ValueError("Invalid action type")

    if action["status"] not in VALID_ACTION_STATUSES:
        raise ValueError("Invalid action status")

    if not isinstance(action["details"], dict):
        raise ValueError("Action details must be a dictionary")  # noqa: TRY004

    file_path = _get_state_path("pending_actions.json")
    lock = FileLock(str(file_path) + ".lock")

    with lock:
        if file_path.exists():
            with file_path.open("r", encoding="utf-8") as file:
                data = json.load(file)
        else:
            data = {"actions": []}

        if not isinstance(data, dict) or not isinstance(data.get("actions"), list):
            raise ValueError("Invalid pending_actions.json structure")  # noqa: TRY004

        existing = next(
            (
                item
                for item in data["actions"]
                if isinstance(item, dict)
                and item.get("action_id") == action["action_id"]
            ),
            None,
        )

        if existing is not None:
            return {
                "status": "DUPLICATE_REQUEST",
                "action": existing,
            }

        saved_action = dict(action)
        data["actions"].append(saved_action)

        _atomic_write(file_path, data)

        return {
            "status": "CREATED",
            "action": saved_action,
        }


def get_pending_action(action_id: str) -> dict | None:
    """Retrieve an action by its ID."""

    if not isinstance(action_id, str) or not action_id.strip():
        return None

    file_path = _get_state_path("pending_actions.json")
    lock = FileLock(str(file_path) + ".lock")

    with lock:
        if not file_path.exists():
            return None

        with file_path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict) or not isinstance(data.get("actions"), list):
            raise ValueError("Invalid pending_actions.json structure")  # noqa: TRY004

        return next(
            (
                item
                for item in data["actions"]
                if isinstance(item, dict) and item.get("action_id") == action_id
            ),
            None,
        )


def update_pending_action_status(
    action_id: str,
    expected_status: str,
    new_status: str,
) -> dict:
    """Atomically change an action only from its expected status."""

    if new_status not in VALID_ACTION_STATUSES:
        raise ValueError("Invalid action status")

    file_path = _get_state_path("pending_actions.json")
    lock = FileLock(str(file_path) + ".lock")

    with lock:
        if not file_path.exists():
            return {"status": "NOT_FOUND"}

        with file_path.open("r", encoding="utf-8") as file:
            data = json.load(file)

        if not isinstance(data, dict) or not isinstance(data.get("actions"), list):
            raise ValueError("Invalid pending_actions.json structure")  # noqa: TRY004

        action = next(
            (
                item
                for item in data["actions"]
                if isinstance(item, dict) and item.get("action_id") == action_id
            ),
            None,
        )

        if action is None:
            return {"status": "NOT_FOUND"}

        if action.get("status") != expected_status:
            return {
                "status": "INVALID_STATUS",
                "action": action,
            }

        action["status"] = new_status

        _atomic_write(file_path, data)

        return {
            "status": "UPDATED",
            "action": action,
        }
