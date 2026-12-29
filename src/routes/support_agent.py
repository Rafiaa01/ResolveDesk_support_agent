"""Endpoints for human support. The manager also acts as the support agent."""

from fastapi import APIRouter, Depends, HTTPException, status

from src.auth.jwt_auth import get_current_user
from src.store.json_store import read_json

router = APIRouter(prefix="/support", tags=["Support"])


def get_current_agent(user: dict = Depends(get_current_user)) -> dict:  # noqa: B008
    """Allow access to managers and support agents."""

    if user.get("role") not in {"manager", "agent"}:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Manager or support agent access required",
        )

    return user


@router.get("/escalations")
def get_waiting_escalations(agent: dict = Depends(get_current_agent)):  # noqa: B008
    """List escalations still waiting for a human, oldest first."""

    escalations = read_json("escalations.json", default=[])
    waiting = sorted(
        (e for e in escalations if e.get("status") == "open"),
        key=lambda e: e.get("created_at", ""),
    )

    return {"count": len(waiting), "escalations": waiting}
