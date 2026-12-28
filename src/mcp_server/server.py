
from mcp.server.mcpserver import Context, MCPServer

from src.mcp_server.auth import get_authenticated_user
from src.mcp_server.guardrails import (
    error_response,
    sanitize_order,
    sanitize_orders,
    validate_order_id,
)
from src.services.order_services import get_order as fetch_order
from src.services.order_services import list_orders as fetch_orders

mcp = MCPServer("ResolveDesk")


@mcp.tool()
def get_order(order_id: str, ctx: Context) -> dict:
    """Retrieve a sanitized order belonging to the authenticated customer."""

    # Input guardrail
    if not validate_order_id(order_id):
        return error_response("INVALID_INPUT")

    # Authentication guardrail
    user = get_authenticated_user(ctx)

    customer_id = user.get("customer_id")

    if user.get("role") != "customer" or not customer_id:
        return error_response("FORBIDDEN")

    # Business logic
    order = fetch_order(order_id, customer_id)

    if order is None:
        return error_response("NOT_FOUND")

    # Output guardrail
    try:
        safe_order = sanitize_order(order)
    except ValueError:
        return error_response("INVALID_OUTPUT")

    return {
        "status": "SUCCESS",
        "order": safe_order,
    }


@mcp.tool()
def list_orders(ctx: Context) -> dict:
    """List sanitized orders belonging to the authenticated customer."""

    # Authentication guardrail
    user = get_authenticated_user(ctx)

    customer_id = user.get("customer_id")

    if user.get("role") != "customer" or not customer_id:
        return error_response("FORBIDDEN")

    # Business logic
    orders = fetch_orders(customer_id)

    # Output guardrail
    try:
        safe_orders = sanitize_orders(orders)
    except ValueError:
        return error_response("INVALID_OUTPUT")

    return {
        "status": "SUCCESS",
        "orders": safe_orders,
    }

mcp_app = mcp.streamable_http_app(
    streamable_http_path="/"
)