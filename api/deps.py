"""FastAPI dependency shims."""
from fastapi import Depends, HTTPException, status

from api.auth import get_current_user, get_current_user_id as current_user_id

__all__ = ["current_user_id", "get_current_user", "require_admin"]


def require_admin(user: dict = Depends(get_current_user)) -> dict:
    """Raise 403 if the authenticated user does not have the admin role."""
    if user.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required.",
        )
    return user
