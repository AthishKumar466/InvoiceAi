"""Database engine, sessions and the exact-value column types."""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timedelta, timezone
from decimal import ROUND_HALF_UP, Decimal
from typing import Iterator

from sqlalchemy import BigInteger, DateTime, create_engine, event, inspect, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from sqlalchemy.types import TypeDecorator

from .config import get_settings


# Seeding replays the real pipeline as if it ran months ago, so the dashboards have
# history. Durations stay real because only the calendar is shifted.
_clock_offset: ContextVar[timedelta] = ContextVar("clock_offset", default=timedelta(0))


def utcnow() -> datetime:
    return datetime.now(timezone.utc) - _clock_offset.get()


@contextmanager
def shifted_clock(as_of: datetime) -> Iterator[None]:
    """Within this block utcnow() behaves as though it were as_of."""
    token = _clock_offset.set(datetime.now(timezone.utc) - as_of)
    try:
        yield
    finally:
        _clock_offset.reset(token)


class ScaledDecimal(TypeDecorator):
    """Stores a Decimal as a scaled integer and returns an exact Decimal.

    SQLite has no exact numeric type: a NUMERIC column silently becomes a float.
    Scaled integers give identical, exact behaviour on SQLite and PostgreSQL, and
    they still support SQL arithmetic and comparison, which the atomic PO balance
    updates rely on.
    """

    impl = BigInteger
    cache_ok = True

    def __init__(self, scale: int = 4):
        super().__init__()
        self.scale = scale
        self.factor = Decimal(10) ** scale
        self.quantum = Decimal(1).scaleb(-scale)

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        scaled = Decimal(str(value)) * self.factor
        return int(scaled.to_integral_value(rounding=ROUND_HALF_UP))

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        return (Decimal(value) / self.factor).quantize(self.quantum)


class UTCDateTime(TypeDecorator):
    """Always timezone-aware UTC, whichever database is underneath."""

    impl = DateTime(timezone=True)
    cache_ok = True

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            raise ValueError("Naive datetime passed to a UTC column")
        return value.astimezone(timezone.utc)

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


class Base(DeclarativeBase):
    pass


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _configure_sqlite(engine: Engine) -> None:
    @event.listens_for(engine, "connect")
    def _on_connect(dbapi_connection, _record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA journal_mode=WAL")
        cursor.execute("PRAGMA synchronous=NORMAL")
        cursor.close()


def get_engine() -> Engine:
    global _engine, _session_factory
    if _engine is None:
        settings = get_settings()
        url = settings.resolved_database_url
        if url.startswith("sqlite"):
            settings.data_dir.mkdir(parents=True, exist_ok=True)
            _engine = create_engine(
                url, connect_args={"check_same_thread": False, "timeout": 30}
            )
            _configure_sqlite(_engine)
        else:
            _engine = create_engine(
                url, pool_pre_ping=True, pool_size=5, max_overflow=5, pool_recycle=280
            )
        _session_factory = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def reset_engine() -> None:
    """Drops the cached engine. Used by tests that switch databases."""
    global _engine, _session_factory
    if _engine is not None:
        _engine.dispose()
    _engine = None
    _session_factory = None


def get_session_factory() -> sessionmaker[Session]:
    get_engine()
    assert _session_factory is not None
    return _session_factory


@contextmanager
def session_scope() -> Iterator[Session]:
    """A session that commits on success and rolls back on any error."""
    session = get_session_factory()()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_db() -> Iterator[Session]:
    """FastAPI dependency."""
    session = get_session_factory()()
    try:
        yield session
    finally:
        session.close()


# Raised whenever a table changes shape. There is no migration framework: every row in
# this app is demonstration data that can be rebuilt, so an outdated database is
# rebuilt instead of migrated. A production system would use Alembic migrations.
SCHEMA_VERSION = 2
# Survive a rebuild: the Gemini cache, so no document is ever sent twice, and the usage
# counter, so a rebuild cannot hand out a fresh daily allowance.
KEPT_TABLES = {"extraction_cache", "api_usage"}


def create_all() -> None:
    from . import models  # noqa: F401  (registers the tables)

    engine = get_engine()
    Base.metadata.create_all(engine)
    with session_scope() as session:
        info = session.get(models.SchemaInfo, 1)
        if info is None:
            session.add(models.SchemaInfo(id=1, version=SCHEMA_VERSION))
        else:
            info.version = SCHEMA_VERSION


def drop_rebuildable() -> None:
    """Drops every table except the kept ones, including tables from older versions."""
    from . import models  # noqa: F401

    engine = get_engine()
    Base.metadata.drop_all(engine, tables=[t for t in Base.metadata.sorted_tables if t.name not in KEPT_TABLES])


def schema_is_outdated() -> bool:
    """True when the database holds tables from an older version of the schema."""
    engine = get_engine()
    tables = set(inspect(engine).get_table_names())
    if "invoices" not in tables:
        return False
    if "schema_info" not in tables:
        return True
    with engine.connect() as connection:
        version = connection.execute(text("select version from schema_info where id = 1")).scalar()
    return version != SCHEMA_VERSION


def prepare_database() -> bool:
    """Creates the tables, first rebuilding an outdated schema. Returns True if rebuilt."""
    rebuilt = schema_is_outdated()
    if rebuilt:
        drop_rebuildable()
    create_all()
    return rebuilt
