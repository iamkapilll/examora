from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.models.user import User, UserRole
from app.schemas.auth import LoginRequest, RegisterRequest


class DuplicateEmailError(Exception):
    """Raised when an account already uses the requested email address."""


class InvalidCredentialsError(Exception):
    """Raised when an account is missing, inactive, or has an invalid password."""


def register_student(database: Session, request: RegisterRequest) -> User:
    existing_user = database.scalar(select(User).where(User.email == request.email))
    if existing_user is not None:
        raise DuplicateEmailError

    user = User(
        full_name=request.full_name,
        email=request.email,
        hashed_password=hash_password(request.password),
        role=UserRole.STUDENT,
    )
    database.add(user)
    try:
        database.commit()
    except IntegrityError as error:
        database.rollback()
        raise DuplicateEmailError from error
    database.refresh(user)
    return user


def authenticate_user(database: Session, request: LoginRequest) -> User:
    user = database.scalar(select(User).where(User.email == str(request.email).lower()))
    if not verify_password(request.password, user.hashed_password if user else None):
        raise InvalidCredentialsError
    if user is None or not user.is_active:
        raise InvalidCredentialsError
    return user


