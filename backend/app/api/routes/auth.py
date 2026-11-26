import secrets
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.security import create_access_token
from app.db.session import get_db
from app.dependencies.auth import CurrentUser, csrf_cookie_options, require_csrf
from app.models.user import User
from app.schemas.auth import (
    CsrfResponse,
    LoginRequest,
    MessageResponse,
    RegisterRequest,
)
from app.schemas.user import UserResponse
from app.services.auth import (
    DuplicateEmailError,
    InvalidCredentialsError,
    authenticate_user,
    register_student,
)

router = APIRouter(prefix="/auth", tags=["authentication"])
Database = Annotated[Session, Depends(get_db)]


def set_access_cookie(response: Response, user: User) -> None:
    settings = get_settings()
    # HttpOnly prevents browser scripts from reading the signed-in session token.
    response.set_cookie(
        key="access_token",
        value=create_access_token(user.id),
        max_age=settings.jwt_access_token_minutes * 60,
        httponly=True,
        **csrf_cookie_options(),
    )


@router.get("/csrf", response_model=CsrfResponse)
def issue_csrf_token(response: Response) -> CsrfResponse:
    token = secrets.token_urlsafe(32)
    response.set_cookie(
        key="csrf_token",
        value=token,
        httponly=False,
        max_age=7200,
        **csrf_cookie_options(),
    )
    return CsrfResponse(csrf_token=token)


@router.post(
    "/register",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_csrf)],
)
def register(request: RegisterRequest, database: Database) -> User:
    try:
        return register_student(database, request)
    except DuplicateEmailError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Email is already registered.",
        ) from None


@router.post("/login", response_model=UserResponse, dependencies=[Depends(require_csrf)])
def login(
    credentials: LoginRequest,
    response: Response,
    database: Database,
) -> User:
    try:
        user = authenticate_user(database, credentials)
    except InvalidCredentialsError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        ) from None

    set_access_cookie(response, user)
    csrf_token = secrets.token_urlsafe(32)
    response.set_cookie(
        key="csrf_token",
        value=csrf_token,
        httponly=False,
        max_age=7200,
        **csrf_cookie_options(),
    )
    return user


@router.post(
    "/logout",
    response_model=MessageResponse,
    dependencies=[Depends(require_csrf)],
)
def logout(response: Response) -> MessageResponse:
    cookie_options = csrf_cookie_options()
    response.delete_cookie(key="access_token", **cookie_options)
    response.delete_cookie(key="csrf_token", **cookie_options)
    return MessageResponse(message="You have been signed out.")


@router.get("/me", response_model=UserResponse)
def get_me(user: CurrentUser) -> User:
    return user
