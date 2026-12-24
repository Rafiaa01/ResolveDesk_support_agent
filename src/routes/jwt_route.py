
from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from src.auth.jwt_auth import (
    create_access_token,
    verify_password,
)
from src.core.log_config import get_logger
from src.services.session_service import create_session
from src.store.json_store import read_json

logger = get_logger("api.auth")

router = APIRouter(prefix="/auth", tags=["Authentication"])


class LoginRequest(BaseModel):
    username: str
    password: str


class LoginResponse(BaseModel):
    access_token: str
    token_type: str
    expires_in: int
    session_id: str | None = None


@router.post("/login", response_model=LoginResponse)
def login(request: LoginRequest):
    users = read_json("users.json", default=[])

    user = next(
        (
            item for item in users
            if item["user_id"] == request.username
        ),
        None,
    )

    # Verify user credentials
    if user is None or not verify_password(
        request.password,
        user["password_hash"],
    ):
        logger.warning(
            "Login failed | Username: %s",
            request.username,
        )

        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password",
        )

    # Generate JWT
    token = create_access_token(
        user_id=user["user_id"],
        role=user["role"],
        customer_id=user["customer_id"],
    )

    # Create or reuse the customer's active session
    session_id = None

    if user["role"] == "customer" and user.get("customer_id"):
        session = create_session(user["customer_id"])
        session_id = session["session_id"]

    logger.info(
        "Login successful | User: %s | Role: %s | Session: %s",
        user["user_id"],
        user["role"],
        session_id,
    )

    return LoginResponse(
        access_token=token,
        token_type="bearer",
        expires_in=3600,
        session_id=session_id,
    )
