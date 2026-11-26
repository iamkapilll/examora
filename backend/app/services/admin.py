from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security import hash_password
from app.models.user import User, UserRole
from app.services.auth import DuplicateEmailError


def create_admin(database: Session, full_name: str, email: str, password: str) -> User:
    normalized_email = email.strip().lower()
    if database.scalar(select(User).where(User.email == normalized_email)) is not None:
        raise DuplicateEmailError

    user = User(
        full_name=" ".join(full_name.split()),
        email=normalized_email,
        hashed_password=hash_password(password),
        role=UserRole.ADMIN,
    )
    database.add(user)
    try:
        database.commit()
    except IntegrityError as error:
        database.rollback()
        raise DuplicateEmailError from error
    database.refresh(user)
    return user
