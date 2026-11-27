from fastapi import APIRouter

from app.api.routes import admin, auth, examinations, ml, proctoring

# Keep business endpoints in one router so FastAPI can mount them under a versioned prefix.
api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(ml.router)
api_router.include_router(proctoring.router)
api_router.include_router(proctoring.admin_router)
api_router.include_router(examinations.student_router)
api_router.include_router(examinations.admin_router)
