from fastapi import APIRouter, Depends, HTTPException, Query, status

from src.auth.jwt_auth import get_current_user
from src.mcp_server.guardrails import validate_refund_id
from src.store.json_store import read_json
from src.store.refund_store import approve_refund, reject_refund

router = APIRouter(
    prefix="/manager",
    tags=["Manager"],
)


def get_current_manager(
    user: dict = Depends(get_current_user),  # noqa: B008
) -> dict:
    """Allow access only to authenticated managers."""

    if user.get("role") != "manager":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manager access required",
        )

    return user


@router.get("/refunds")
def get_all_refunds(
    refund_status: str | None = Query(default=None, alias="status"),
    manager: dict = Depends(get_current_manager),  # noqa: B008
):
    """List all refunds, optionally filtered by status."""

    if refund_status == "pending":
        refund_status = "pending_approval"

    allowed_statuses = {
        "pending_approval",
        "processing",
        "rejected",
        "paid",
    }

    if refund_status is not None and refund_status not in allowed_statuses:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid status. Allowed values: {sorted(allowed_statuses)}",
        )

    data = read_json(
        "refunds.json",
        default={
            "refunds": [],
            "unit_claims": {},
            "idempotency": {},
        },
    )

    if (
        not isinstance(data, dict)
        or not isinstance(data.get("refunds"), list)
    ):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Invalid refund storage structure",
        )

    refunds = [
        refund
        for refund in data["refunds"]
        if (
            isinstance(refund, dict)
            and (
                refund_status is None
                or refund.get("status") == refund_status
            )
        )
    ]

    return {
        "count": len(refunds),
        "refunds": refunds,
    }


@router.get("/refunds/pending")
def get_pending_refunds(
    manager: dict = Depends(get_current_manager),  # noqa: B008
):
    """List refunds awaiting manager approval."""

    data = read_json(
        "refunds.json",
        default={
            "refunds": [],
            "unit_claims": {},
            "idempotency": {},
        },
    )

    if (
        not isinstance(data, dict)
        or not isinstance(data.get("refunds"), list)
    ):
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Invalid refund storage structure",
        )

    pending = [
        {
            "refund_id": refund.get("refund_id"),
            "order_id": refund.get("order_id"),
            "quantity": refund.get("quantity"),
            "unit_ids": refund.get("unit_ids", []),
            "amount_pkr": refund.get("amount_pkr"),
            "claim_type": refund.get("claim_type"),
            "reason": refund.get("reason"),
            "created_at": refund.get("created_at"),
            "status": refund.get("status"),
        }
        for refund in data["refunds"]
        if (
            isinstance(refund, dict)
            and refund.get("status") == "pending_approval"
        )
    ]

    return {
        "count": len(pending),
        "refunds": pending,
    }


@router.post("/refunds/{refund_id}/approve")
def approve_pending_refund(
    refund_id: str,
    manager: dict = Depends(get_current_manager),  # noqa: B008
):
    """Approve a refund awaiting manager approval."""

    if not validate_refund_id(refund_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid refund ID",
        )

    try:
        result = approve_refund(
    refund_id,
    manager_id=manager["sub"],
)
    except ValueError as error:
        if str(error) == "Refund not found":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Refund not found",
            ) from error

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error

    if result["status"] == "NOT_FOUND":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Refund not found",
        )

    if result["status"] == "INVALID_STATUS":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Refund is not awaiting approval",
        )

    return result


@router.post("/refunds/{refund_id}/reject")
def reject_pending_refund(
    refund_id: str,
    manager: dict = Depends(get_current_manager),  # noqa: B008
):
    """Reject a refund awaiting manager approval."""

    if not validate_refund_id(refund_id):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Invalid refund ID",
        )

    try:
        result = reject_refund(
    refund_id,
    manager_id=manager["sub"],
)
    except ValueError as error:
        if str(error) == "Refund not found":
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Refund not found",
            ) from error

        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(error),
        ) from error

    if result["status"] == "NOT_FOUND":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Refund not found",
        )

    if result["status"] == "INVALID_STATUS":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Refund is not awaiting approval",
        )

    return result