import logging
import os

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

log = logging.getLogger("pickthree")

LOCAL_SQLITE = "sqlite:///./pickthree.db"


class Base(DeclarativeBase):
    pass


def normalize_url(url: str) -> str:
    """Hosted Postgres providers hand out postgres:// or postgresql:// URLs.
    SQLAlchemy needs the driver named explicitly to use psycopg 3."""
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url.startswith("postgresql://"):
        url = "postgresql+psycopg://" + url[len("postgresql://"):]
    return url


def make_engine(url: str | None = None) -> Engine:
    raw = url or os.environ.get("DATABASE_URL")
    if not raw:
        log.warning(
            "DATABASE_URL is not set. Using local SQLite at %s. On a hosted server this file is "
            "wiped on every redeploy, so the shortlist would not persist.", LOCAL_SQLITE,
        )
        raw = LOCAL_SQLITE
    url = normalize_url(raw)
    if url.startswith("sqlite"):
        return create_engine(url, connect_args={"check_same_thread": False})
    # pool_pre_ping: serverless Postgres (Neon) closes idle connections; without
    # this the first request after a quiet period fails.
    return create_engine(url, pool_pre_ping=True, pool_size=5, max_overflow=5)


def make_session_factory(engine: Engine) -> sessionmaker:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
