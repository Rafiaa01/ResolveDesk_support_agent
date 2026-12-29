"""Service for creating and managing customer chat sessions."""

import uuid
from datetime import datetime, timezone

from src.core.log_config import get_logger
from src.store.json_store import (
    append_json,
    append_to_json_list_field,
    read_json,
    update_json,
)

logger = get_logger("services.session")


def get_active_session(customer_id: str) -> dict | None:
    """Find the customer's active chat session."""

    sessions = read_json("conversations.json", default=[])

    for session in sessions:
        if (
            session.get("customer_id") == customer_id
            and session.get("status") == "active"
            # After a safety report, the next login starts a new conversation.
            and not session.get("safety_hold")
        ):
            return session

    return None


def create_session(customer_id: str) -> dict:
    """Create a new chat session for a customer."""

    if not customer_id:
        raise ValueError("Customer ID is required")

    existing_session = get_active_session(customer_id)

    if existing_session:
        logger.info(
            "Existing active session reused | Customer: %s | Session: %s",
            customer_id,
            existing_session["session_id"],
        )
        return existing_session

    now = datetime.now(timezone.utc).isoformat()  # noqa: UP017

    session = {
        "session_id": str(uuid.uuid4()),
        "customer_id": customer_id,
        "status": "active",
        "messages": [],
        "created_at": now,
        "updated_at": now,
    }

    append_json("conversations.json", session)

    logger.info(
        "New chat session created | Customer: %s | Session: %s",
        customer_id,
        session["session_id"],
    )

    return session


def get_session_by_id(session_id: str) -> dict | None:
    """Find a chat session by its ID."""

    sessions = read_json("conversations.json", default=[])

    for session in sessions:
        if session.get("session_id") == session_id:
            return session

    return None


def add_message(
    session_id: str,
    role: str,
    content: str,
) -> None:
    """Append a user or assistant message to a chat session."""

    if role not in {"user", "assistant"}:
        raise ValueError("Invalid message role")

    if not content or not content.strip():
        raise ValueError("Message content cannot be empty")

    session = get_session_by_id(session_id)

    if session is None:
        raise ValueError("Chat session not found")

    if session.get("status") != "active":
        raise ValueError("Chat session is not active")

    timestamp = datetime.now(timezone.utc).isoformat()  # noqa: UP017

    message = {
        "role": role,
        "content": content,
        "timestamp": timestamp,
    }

    append_to_json_list_field(
        filename="conversations.json",
        key="session_id",
        value=session_id,
        field="messages",
        item=message,
    )

    update_json(
        filename="conversations.json",
        key="session_id",
        value=session_id,
        updates={"updated_at": timestamp},
    )

    logger.info(
        "Chat message saved | Session: %s | Role: %s",
        session_id,
        role,
    )


def set_pending_action_id(
    session_id: str,
    action_id: str,
) -> None:
    """Store the pending action ID in the customer's session."""

    if not session_id or not action_id:
        raise ValueError("Session ID and action ID are required")

    session = get_session_by_id(session_id)

    if session is None:
        raise ValueError("Chat session not found")

    update_json(
        filename="conversations.json",
        key="session_id",
        value=session_id,
        updates={"pending_action_id": action_id},
    )


def clear_pending_action_id(session_id: str) -> None:
    """Clear the pending action ID after confirmation or cancellation."""

    if not session_id:
        raise ValueError("Session ID is required")

    session = get_session_by_id(session_id)

    if session is None:
        raise ValueError("Chat session not found")

    update_json(
        filename="conversations.json",
        key="session_id",
        value=session_id,
        updates={"pending_action_id": None},
    )
