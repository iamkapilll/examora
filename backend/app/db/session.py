from collections.abc import Generator

from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.db.connection import build_database_url

database_url = build_database_url(get_settings().database_url)
engine_options: dict[str, object] = {"pool_pre_ping": True}
if database_url.drivername.startswith("sqlite"):
    engine_options["connect_args"] = {"check_same_thread": False}

engine = create_engine(database_url, **engine_options)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False)


def get_db() -> Generator[Session, None, None]:
    # One short-lived SQLAlchemy session is yielded for each HTTP request.
    database = SessionLocal()
    try:
        yield database
    finally:
        database.close()
