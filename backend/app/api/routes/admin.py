from fastapi import APIRouter
from sqlalchemy import func, select

from app.dependencies.auth import Database
from app.dependencies.roles import AdminUser
from app.models.user import User, UserRole
from app.schemas.user import AdminOverviewResponse

router = APIRouter(prefix="/admin", tags=["administration"])


@router.get("/overview", response_model=AdminOverviewResponse)
def get_overview(user: AdminUser, database: Database) -> AdminOverviewResponse:
    student_count = database.scalar(
        select(func.count()).select_from(User).where(User.role == UserRole.STUDENT)
    )
    admin_count = database.scalar(
        select(func.count()).select_from(User).where(User.role == UserRole.ADMIN)
    )
    active_user_count = database.scalar(
        select(func.count()).select_from(User).where(User.is_active)
    )
    return AdminOverviewResponse(
        student_count=student_count or 0,
        admin_count=admin_count or 0,
        active_user_count=active_user_count or 0,
        authenticated_admin=user,
    )
