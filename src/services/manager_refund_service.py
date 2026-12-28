
from src.store.refund_store import approve_refund, reject_refund


def manager_approve_refund(
    refund_id: str,
    manager_id: str,
) -> dict:
    """Approve a refund and record the authenticated manager."""

    if not isinstance(refund_id, str) or not refund_id.strip():
        return {"status": "INVALID_REFUND_ID"}

    if not isinstance(manager_id, str) or not manager_id.strip():
        return {"status": "INVALID_MANAGER_ID"}

    try:
        return approve_refund(
            refund_id.strip(),
            manager_id=manager_id.strip(),
        )
    except ValueError as error:
        return {
            "status": "APPROVAL_FAILED",
            "message": str(error),
        }


def manager_reject_refund(
    refund_id: str,
    manager_id: str,
) -> dict:
    """Reject a refund and record the authenticated manager."""

    if not isinstance(refund_id, str) or not refund_id.strip():
        return {"status": "INVALID_REFUND_ID"}

    if not isinstance(manager_id, str) or not manager_id.strip():
        return {"status": "INVALID_MANAGER_ID"}

    try:
        return reject_refund(
            refund_id.strip(),
            manager_id=manager_id.strip(),
        )
    except ValueError as error:
        return {
            "status": "REJECTION_FAILED",
            "message": str(error),
        }
