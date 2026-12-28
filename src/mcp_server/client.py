
import json
import os

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

READ_MCP_URL = os.getenv(
    "READ_MCP_URL",
    "http://127.0.0.1:8000/mcp/",
)

WRITE_MCP_URL = os.getenv(
    "WRITE_MCP_URL",
    "http://127.0.0.1:8000/write-mcp/",
)

INTERNAL_MCP_SECRET = os.getenv("INTERNAL_MCP_SECRET")


async def _call_mcp_tool(
    url: str,
    tool_name: str,
    arguments: dict,
    headers: dict,
) -> dict:
    """Execute an authenticated MCP tool call."""

    async with httpx2.AsyncClient(  # noqa: SIM117
        headers=headers,
    ) as http_client:

        async with streamable_http_client(
            url,
            http_client=http_client,
        ) as (read_stream, write_stream):

            async with ClientSession(
                read_stream,
                write_stream,
            ) as session:

                await session.initialize()

                result = await session.call_tool(
                    tool_name,
                    arguments=arguments,
                )

                if result.is_error:
                    return {
                        "status": "ERROR",
                        "message": "MCP tool call failed.",
                    }

                if result.structured_content is not None:
                    return result.structured_content

                for item in result.content:
                    if hasattr(item, "text"):
                        try:
                            parsed = json.loads(item.text)

                            if isinstance(parsed, dict):
                                return parsed

                            return {
                                "status": "SUCCESS",
                                "data": parsed,
                            }

                        except json.JSONDecodeError:
                            return {
                                "status": "ERROR",
                                "message": item.text,
                            }

                return {
                    "status": "ERROR",
                    "message": "MCP returned an empty response.",
                }


async def call_read_tool(
    tool_name: str,
    arguments: dict,
    access_token: str,
) -> dict:
    """Call an authenticated read-only MCP tool."""

    headers = {
        "Authorization": f"Bearer {access_token}",
    }

    return await _call_mcp_tool(
        url=READ_MCP_URL,
        tool_name=tool_name,
        arguments=arguments,
        headers=headers,
    )


async def call_write_tool(
    tool_name: str,
    arguments: dict,
    access_token: str,
) -> dict:
    """Call a protected write MCP tool through the trusted backend."""

    if not INTERNAL_MCP_SECRET:
        return {
            "status": "ERROR",
            "message": "Internal MCP authentication is not configured.",
        }

    headers = {
        "Authorization": f"Bearer {access_token}",
        "X-Internal-MCP-Secret": INTERNAL_MCP_SECRET,
    }

    return await _call_mcp_tool(
        url=WRITE_MCP_URL,
        tool_name=tool_name,
        arguments=arguments,
        headers=headers,
    )
