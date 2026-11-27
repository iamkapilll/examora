from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, status

from app.dependencies.auth import CurrentUser
from app.models.user import User, UserRole


def require_role(required_role: UserRole) -> Callable[..., User]:
    # Roles are checked against the database-backed account, never a client-supplied value.
    def role_dependency(user: CurrentUser) -> User:
        if user.role != required_role:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied.")
        return user

    return role_dependency


AdminUser = Annotated[User, Depends(require_role(UserRole.ADMIN))]
StudentUser = Annotated[User, Depends(require_role(UserRole.STUDENT))]
