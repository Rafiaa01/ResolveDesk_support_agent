
import time

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from src.auth.jwt_auth import get_current_user
from src.core.log_config import get_logger
from src.rag.pipeline import answer_question
from src.services.session_service import (
    add_message,
    get_session_by_id,
)

logger = get_logger("api.chat")
router = APIRouter(tags=["Chat"])

bearer_scheme = HTTPBearer()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    session_id: str


class ChatResponse(BaseModel):
    answer: str
    verified: bool
    safety_escalation: bool
    safety_category: str | None = None
    escalation_id: str | None = None


@router.post("/chat", response_model=ChatResponse)
def chat(
    request: ChatRequest,
    current_user: dict = Depends(get_current_user),  # noqa: B008
    credentials: HTTPAuthorizationCredentials = Depends(bearer_scheme),  # noqa: B008
):
    start_time = time.perf_counter()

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

    # Preserve the original signed JWT for authenticated MCP calls.
    access_token = credentials.credentials

    # Validate session ownership and status.
    session = get_session_by_id(request.session_id)

    if session is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Chat session not found",
        )

    if session.get("customer_id") != customer_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You cannot access another customer's session",
        )

    if session.get("status") != "active":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Chat session is not active",
        )

    logger.info(
        "Chat request received | Customer: %s | Session: %s",
        customer_id,
        request.session_id,
    )

    add_message(
        session_id=request.session_id,
        role="user",
        content=request.message,
    )

    result = answer_question(
    query=request.message,
    customer_id=customer_id,
    access_token=access_token,
    session_id=request.session_id,
)

    add_message(
        session_id=request.session_id,
        role="assistant",
        content=result["answer"],
    )

    elapsed_ms = (time.perf_counter() - start_time) * 1000

    logger.info(
        "Chat request completed | Customer: %s | Session: %s | Verified: %s | Safety: %s | Total time: %.2f ms",
        customer_id,
        request.session_id,
        result["verified"],
        result["safety_escalation"],
        elapsed_ms,
    )

    return ChatResponse(
        answer=result["answer"],
        verified=result["verified"],
        safety_escalation=result["safety_escalation"],
        safety_category=result["safety_category"],
        escalation_id=result["escalation_id"],
    )
