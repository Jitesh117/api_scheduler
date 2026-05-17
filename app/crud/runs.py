from datetime import datetime
from typing import Optional

from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Run, Attempt, RunStatus, ErrorClass, utcnow


async def get_run(db: AsyncSession, run_id: int) -> Run | None:
    result = await db.execute(
        select(Run)
        .where(Run.id == run_id)
        .options(selectinload(Run.attempts))
    )
    return result.scalar_one_or_none()


async def list_runs(
    db: AsyncSession,
    schedule_id: Optional[int] = None,
    status: Optional[RunStatus] = None,
    from_time: Optional[datetime] = None,
    to_time: Optional[datetime] = None,
    page: int = 1,
    limit: int = 20,
) -> tuple[list[Run], int]:
    offset = (page - 1) * limit

    base_query = select(Run)
    count_query = select(func.count()).select_from(Run)

    filters = []
    if schedule_id is not None:
        filters.append(Run.schedule_id == schedule_id)
    if status is not None:
        filters.append(Run.status == status)
    if from_time is not None:
        filters.append(Run.created_at >= from_time)
    if to_time is not None:
        filters.append(Run.created_at <= to_time)

    for f in filters:
        base_query = base_query.where(f)
        count_query = count_query.where(f)

    total = (await db.execute(count_query)).scalar_one()

    result = await db.execute(
        base_query
        .order_by(Run.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    return list(result.scalars().all()), total


async def create_run(
    db: AsyncSession,
    schedule_id: int,
    scheduled_at: datetime,
    status: RunStatus = RunStatus.PENDING,
) -> Run:
    run = Run(
        schedule_id=schedule_id,
        scheduled_at=scheduled_at,
        status=status,
    )
    db.add(run)
    await db.flush()
    return run


async def mark_run_running(db: AsyncSession, run: Run) -> Run:
    run.status = RunStatus.RUNNING
    run.started_at = utcnow()
    await db.commit()
    await db.refresh(run)
    return run


async def mark_run_complete(
    db: AsyncSession,
    run: Run,
    status: RunStatus,
    latency_ms: Optional[int] = None,
    response_status_code: Optional[int] = None,
    response_size_bytes: Optional[int] = None,
    error_class: Optional[ErrorClass] = None,
    error_detail: Optional[str] = None,
) -> Run:
    run.status = status
    run.ended_at = utcnow()
    run.latency_ms = latency_ms
    run.response_status_code = response_status_code
    run.response_size_bytes = response_size_bytes
    run.error_class = error_class
    run.error_detail = error_detail
    await db.commit()
    await db.refresh(run)
    return run


async def create_attempt(
    db: AsyncSession,
    run_id: int,
    attempt_number: int,
    status: RunStatus,
    started_at: Optional[datetime] = None,
    ended_at: Optional[datetime] = None,
    latency_ms: Optional[int] = None,
    response_status_code: Optional[int] = None,
    response_size_bytes: Optional[int] = None,
    error_class: Optional[ErrorClass] = None,
    error_detail: Optional[str] = None,
) -> Attempt:
    attempt = Attempt(
        run_id=run_id,
        attempt_number=attempt_number,
        status=status,
        started_at=started_at,
        ended_at=ended_at,
        latency_ms=latency_ms,
        response_status_code=response_status_code,
        response_size_bytes=response_size_bytes,
        error_class=error_class,
        error_detail=error_detail,
    )
    db.add(attempt)
    await db.commit()
    await db.refresh(attempt)
    return attempt


async def get_attempts_for_run(
    db: AsyncSession,
    run_id: int,
) -> list[Attempt]:
    result = await db.execute(
        select(Attempt)
        .where(Attempt.run_id == run_id)
        .order_by(Attempt.attempt_number.asc())
    )
    return list(result.scalars().all())