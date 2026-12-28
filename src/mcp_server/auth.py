
import hmac
import os

from dotenv import load_dotenv
from mcp.server.mcpserver import Context
from mcp.shared.exceptions import MCPError
from mcp.types import ErrorData

from src.auth.jwt_auth import decode_access_token

load_dotenv()

INTERNAL_MCP_SECRET = os.getenv("INTERNAL_MCP_SECRET")


def _authentication_error():
    raise MCPError(
        ErrorData(
            code=-32001,
            message="Authentication failed.",
        )
    )


def get_authenticated_user(ctx: Context) -> dict:
    """Authenticate an MCP request using its HTTP bearer token."""

    try:
        request = ctx.request_context.request

        if request is None:
            _authentication_error()

        authorization = request.headers.get("authorization", "")
        scheme, _, token = authorization.partition(" ")

        if scheme.lower() != "bearer" or not token.strip():
            _authentication_error()

        return decode_access_token(token.strip())

    except MCPError:
        raise
    except Exception:  # noqa: BLE001
        _authentication_error()


def verify_internal_backend(ctx: Context) -> None:
    """Allow requests only from the trusted backend."""

    supplied_secret = ""

    if INTERNAL_MCP_SECRET:
        request = ctx.request_context.request

        if request is not None:
            supplied_secret = request.headers.get(
                "x-internal-mcp-secret",
                "",
            )

    if (
        not INTERNAL_MCP_SECRET
        or not supplied_secret
        or not hmac.compare_digest(
            supplied_secret,
            INTERNAL_MCP_SECRET,
        )
    ):
        _authentication_error()
