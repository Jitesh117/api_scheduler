"""Shared fixtures for all tests.

Architecture:
    - postgres_url: spun up once per test session via testcontainers
    - engine / tables: created once per session
    - db: fresh transaction per test, rolled back after — no state leaks
    - factories: convenience helpers to create test data
"""
import asyncio
from datetime import datetime, timezone, timedelta
from typing import AsyncGenerator

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    AsyncEngine,
    async_sessionmaker,
    create_async_engine,
)
from testcontainers.postgres import PostgresContainer

from app.models import Base, Target, Schedule, Run, ScheduleStatus, RunStatus, HttpMethod
from app.db import AsyncSessionLocal


# ---------------------------------------------------------------------------
# Postgres container — started once for the entire test session
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session")
def postgres_url():
    """
    Spins up a real Postgres container for the test session.
    All tests share this instance — tables are recreated per session.
    """
    with PostgresContainer("postgres:16-alpine") as pg:
        url = pg.get_connection_url().replace(
            "postgresql+psycopg2://", "postgresql+asyncpg://"
        )
        yield url


@pytest.fixture(scope="session")
def event_loop():
    """Create event loop for session."""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    yield loop
    loop.close()


@pytest.fixture(scope="session")
async def engine(postgres_url: str) -> AsyncGenerator[AsyncEngine, None]:
    """Creates all tables once per session."""
    from sqlalchemy.pool import NullPool
    _engine = create_async_engine(
        postgres_url,
        echo=False,
        poolclass=NullPool,
        pool_pre_ping=True,
    )

    async with _engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    yield _engine
    await _engine.dispose()


@pytest.fixture(scope="session")
def session_factory(engine: AsyncEngine):
    return async_sessionmaker(
        bind=engine,
        expire_on_commit=False,
    )


# ---------------------------------------------------------------------------
# Per-test DB session — rolls back after each test, no state leaks
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def db(session_factory) -> AsyncGenerator[AsyncSession, None]:
    """Provides a fresh DB session per test."""
    async with session_factory() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


# ---------------------------------------------------------------------------
# Override the app's AsyncSessionLocal to use the test DB
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture(autouse=True)
async def override_session_factory(session_factory, monkeypatch):
    """Patches AsyncSessionLocal so scheduler/worker code uses the test DB."""
    monkeypatch.setattr(
        "app.db.AsyncSessionLocal",
        session_factory,
    )
    monkeypatch.setattr(
        "app.scheduler.loop.AsyncSessionLocal",
        session_factory,
    )
    monkeypatch.setattr(
        "app.scheduler.worker.AsyncSessionLocal",
        session_factory,
    )
    monkeypatch.setattr(
        "app.scheduler.reaper.AsyncSessionLocal",
        session_factory,
    )


# ---------------------------------------------------------------------------
# Data factories
# ---------------------------------------------------------------------------

async def make_target(
    db: AsyncSession,
    url: str = "https://httpbin.org/post",
    method: HttpMethod = HttpMethod.POST,
    headers: dict | None = None,
    body: dict | None = None,
    timeout_connect_seconds: float = 5.0,
    timeout_read_seconds: float = 10.0,
    timeout_total_seconds: float = 30.0,
) -> Target:
    target = Target(
        url=url,
        method=method,
        headers=headers,
        body=body,
        timeout_connect_seconds=timeout_connect_seconds,
        timeout_read_seconds=timeout_read_seconds,
        timeout_total_seconds=timeout_total_seconds,
    )
    db.add(target)
    await db.flush()
    return target


async def make_schedule(
    db: AsyncSession,
    target: Target,
    interval_seconds: int = 60,
    duration_seconds: int | None = None,
    status: ScheduleStatus = ScheduleStatus.ACTIVE,
    next_run_at: datetime | None = None,
    ends_at: datetime | None = None,
) -> Schedule:
    now = datetime.now(timezone.utc)
    schedule = Schedule(
        target_id=target.id,
        interval_seconds=interval_seconds,
        duration_seconds=duration_seconds,
        status=status,
        next_run_at=next_run_at or now,
        ends_at=ends_at,
    )
    if duration_seconds and not ends_at:
        schedule.ends_at = now + timedelta(seconds=duration_seconds)
    db.add(schedule)
    await db.flush()
    return schedule


async def make_run(
    db: AsyncSession,
    schedule: Schedule,
    status: RunStatus = RunStatus.PENDING,
    scheduled_at: datetime | None = None,
    started_at: datetime | None = None,
) -> Run:
    run = Run(
        schedule_id=schedule.id,
        status=status,
        scheduled_at=scheduled_at or datetime.now(timezone.utc),
        started_at=started_at,
    )
    db.add(run)
    await db.flush()
    return run