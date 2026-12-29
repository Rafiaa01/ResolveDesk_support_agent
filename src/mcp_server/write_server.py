from mcp.server.mcpserver import Context, MCPServer

from src.mcp_server.auth import (
    get_authenticated_user,
    verify_internal_backend,
)
from src.mcp_server.guardrails import (
    validate_claim_type,
    validate_order_id,
    validate_quantity,
    validate_refund_id,
)
from src.services.order_services import get_order as fetch_order
from src.services.pending_action_executor import execute_customer_action
from src.services.pending_action_service import (
    cancel_customer_action,
    confirm_customer_action,
    create_customer_action,
)
from src.store.refund_store import (
    approve_refund,
    reject_refund,
)

mcp = MCPServer("ResolveDesk-Write")


def _get_authorized_user(ctx: Context) -> dict:
    """Verify the backend secret and authenticate the user."""

    verify_internal_backend(ctx)
    return get_authenticated_user(ctx)


@mcp.tool()
def create_refund_action(
    order_id: str,
    claim_type: str,
    quantity: int,
    ctx: Context,
    customer_choice: str | None = None,
    item_condition: str | None = None,
) -> dict:
    """Create a refund action awaiting customer confirmation."""

    user = _get_authorized_user(ctx)

    if user.get("role") != "customer":
        return {"status": "FORBIDDEN"}

    customer_id = user.get("customer_id")

    if not customer_id:
        return {"status": "UNAUTHORIZED"}

    if not validate_order_id(order_id):
        return {"status": "INVALID_ORDER_ID"}

    if not validate_claim_type(claim_type):
        return {"status": "INVALID_CLAIM_TYPE"}

    if not validate_quantity(quantity):
        return {"status": "INVALID_QUANTITY"}

    if customer_choice is not None:  # noqa: SIM102
        if customer_choice not in {"refund", "repair"}:
            return {"status": "INVALID_CUSTOMER_CHOICE"}

    if item_condition is not None:  # noqa: SIM102
        if not isinstance(item_condition, str) or item_condition not in {
            "opened",
            "unopened",
        }:
            return {"status": "INVALID_ITEM_CONDITION"}

    order = fetch_order(order_id, customer_id)

    if not order:
        return {"status": "NOT_FOUND"}

    return create_customer_action(
        customer_id=customer_id,
        order_id=order_id,
        action_type="refund",
        details={
            "claim_type": claim_type,
            "quantity": quantity,
            "customer_choice": customer_choice,
            "item_condition": item_condition,
        },
    )


@mcp.tool()
def create_repair_action(
    order_id: str,
    claim_type: str,
    ctx: Context,
    customer_choice: str | None = None,
    defect_cause: str | None = None,
) -> dict:
    """Create a repair action awaiting customer confirmation."""

    user = _get_authorized_user(ctx)

    if user.get("role") != "customer":
        return {"status": "FORBIDDEN"}

    customer_id = user.get("customer_id")

    if not customer_id:
        return {"status": "UNAUTHORIZED"}

    if not validate_order_id(order_id):
        return {"status": "INVALID_ORDER_ID"}

    if not validate_claim_type(claim_type):
        return {"status": "INVALID_CLAIM_TYPE"}

    order = fetch_order(order_id, customer_id)

    if not order:
        return {"status": "NOT_FOUND"}

    return create_customer_action(
        customer_id=customer_id,
        order_id=order_id,
        action_type="repair",
        details={
            "claim_type": claim_type,
            "customer_choice": customer_choice,
            "defect_cause": defect_cause,
        },
    )


@mcp.tool()
def confirm_action(
    action_id: str,
    ctx: Context,
) -> dict:
    """Confirm and execute a pending customer action."""

    user = _get_authorized_user(ctx)

    if user.get("role") != "customer":
        return {"status": "FORBIDDEN"}

    customer_id = user.get("customer_id")

    if not customer_id:
        return {"status": "UNAUTHORIZED"}

    confirmation = confirm_customer_action(
        action_id=action_id,
        authenticated_customer_id=customer_id,
    )

    if confirmation.get("status") != "UPDATED":
        return confirmation

    return execute_customer_action(
        action_id=action_id,
        authenticated_customer_id=customer_id,
    )


@mcp.tool()
def cancel_action(
    action_id: str,
    ctx: Context,
) -> dict:
    """Cancel an action awaiting confirmation."""

    user = _get_authorized_user(ctx)

    if user.get("role") != "customer":
        return {"status": "FORBIDDEN"}

    customer_id = user.get("customer_id")

    if not customer_id:
        return {"status": "UNAUTHORIZED"}

    return cancel_customer_action(
        action_id=action_id,
        authenticated_customer_id=customer_id,
    )


# Manager actions for approving or rejecting refunds. Only managers can approve or reject refunds, and they must provide a valid refund ID.
@mcp.tool()
def approve_refund_action(
    refund_id: str,
    ctx: Context,
) -> dict:
    """Approve a pending refund as a manager."""

    user = _get_authorized_user(ctx)

    if user.get("role") != "manager":
        return {"status": "FORBIDDEN"}

    if not validate_refund_id(refund_id):
        return {"status": "INVALID_REFUND_ID"}

    return approve_refund(
        refund_id,
        manager_id=user["sub"],
    )


@mcp.tool()
def reject_refund_action(
    refund_id: str,
    ctx: Context,
) -> dict:
    """Reject a pending refund as a manager."""

    user = _get_authorized_user(ctx)

    if user.get("role") != "manager":
        return {"status": "FORBIDDEN"}

    if not validate_refund_id(refund_id):
        return {"status": "INVALID_REFUND_ID"}

    return reject_refund(
        refund_id,
        manager_id=user["sub"],
    )


mcp_app = mcp.streamable_http_app(streamable_http_path="/")
