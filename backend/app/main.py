import asyncio
import logging
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.api.router import api_router
from app.api.routes.exam_websockets import router as examination_websocket_router
from app.api.routes.system import router as system_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import SessionLocal
from app.exams.attempts import expire_due_attempts
from app.exams.catalog import update_exam_lifecycle
from app.proctoring.landmarks import close_landmarker_service

settings = get_settings()
configure_logging()
logger = logging.getLogger("examora.api")


@asynccontextmanager
async def lifespan(_application: FastAPI) -> AsyncIterator[None]:
    deadline_task = asyncio.create_task(_deadline_maintenance(), name="exam-deadline-maintenance")
    try:
        yield
    finally:
        deadline_task.cancel()
        with suppress(asyncio.CancelledError):
            await deadline_task
        close_landmarker_service()


def _run_deadline_sweep() -> None:
    database = SessionLocal()
    try:
        expire_due_attempts(database)
        update_exam_lifecycle(database)
    except Exception as error:
        logger.error(
            "Examination maintenance sweep failed",
            extra={"event": "exam_maintenance_error", "exception_type": type(error).__name__},
        )
        database.rollback()
    finally:
        database.close()


async def _deadline_maintenance() -> None:
    while True:
        await asyncio.sleep(5)
        await asyncio.to_thread(_run_deadline_sweep)


app = FastAPI(
    title="Examora AI API",
    description=(
        "Examora AI examination, account, machine-learning, and human-reviewed proctoring API."
    ),
    version="4.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)
app.include_router(api_router, prefix="/api/v1")
app.include_router(system_router)
app.include_router(examination_websocket_router)


@app.exception_handler(StarletteHTTPException)
async def handle_http_error(_request: Request, error: StarletteHTTPException) -> JSONResponse:
    detail: object = error.detail
    if not isinstance(detail, str | list | dict):
        detail = "Request could not be completed."
    return JSONResponse(
        status_code=error.status_code,
        content={"detail": detail},
        headers=error.headers,
    )


@app.exception_handler(RequestValidationError)
async def handle_validation_error(_request: Request, error: RequestValidationError) -> JSONResponse:
    details: list[Mapping[str, object]] = [
        {"loc": item["loc"], "msg": item["msg"], "type": item["type"]} for item in error.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": details})


@app.exception_handler(Exception)
async def handle_unexpected_error(_request: Request, error: Exception) -> JSONResponse:
    logger.error(
        "Unhandled request error",
        extra={"event": "request_error", "exception_type": type(error).__name__},
    )
    return JSONResponse(
        status_code=500,
        content={"detail": "An internal server error occurred."},
    )
