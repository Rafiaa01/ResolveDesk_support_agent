from fastapi import APIRouter, Depends, HTTPException, status

from src.auth.jwt_auth import get_current_user
from src.core.log_config import get_logger
from src.services.session_service import get_session_by_id

logger = get_logger("api.sessions")

router = APIRouter(
    prefix="/sessions",
    tags=["Sessions"],
)


@router.get("/{session_id}/messages")
def get_session_messages(
    session_id: str,
    current_user: dict = Depends(get_current_user),  # noqa: B008
):
    # Only customers can access customer conversation history.
    if current_user.get("role") != "customer":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Customer access required",
        )

    customer_id = current_user.get("customer_id")

    if not customer_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Customer identity missing from token",
        )

    # Find the requested session.
    session = get_session_by_id(session_id)

    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat session not found",
        )

    # Verify session ownership.
    if session.get("customer_id") != customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot access another customer's conversation",
        )

    logger.info(
        "Conversation history retrieved | Customer: %s | Session: %s | Messages: %s",
        customer_id,
        session_id,
        len(session.get("messages", [])),
    )

    return {
        "session_id": session_id,
        "customer_id": customer_id,
        "messages": session.get("messages", []),
    }
