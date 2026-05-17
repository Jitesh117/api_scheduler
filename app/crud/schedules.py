from datetime import datetime, timedelta, timezone

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Schedule, utcnow
from app.schemas.schedules import ScheduleCreate, ScheduleUpdate


async def create_schedule(db: AsyncSession, data: ScheduleCreate) -> Schedule:
    schedule = Schedule(
        target_id=data.target_id,
        interval_seconds=data.interval_seconds,
        duration_seconds=data.duration_seconds,
        next_run_at=data.next_run_at or utcnow(),
        ends_at=data.ends_at,
    )

    if data.duration_seconds and not data.ends_at:
        schedule.ends_at = utcnow() + timedelta(seconds=data.duration_seconds)

    db.add(schedule)
    await db.commit()
    await db.refresh(schedule)
    return schedule


async def get_schedule(db: AsyncSession, schedule_id: int) -> Schedule | None:
    result = await db.execute(
        select(Schedule).where(Schedule.id == schedule_id)
    )
    return result.scalar_one_or_none()


async def list_schedules(
    db: AsyncSession,
    page: int = 1,
    limit: int = 20,
    target_id: int | None = None,
    status=None,
) -> tuple[list[Schedule], int]:
    offset = (page - 1) * limit

    query = select(Schedule)
    count_query = select(func.count()).select_from(Schedule)

    if target_id is not None:
        query = query.where(Schedule.target_id == target_id)
        count_query = count_query.where(Schedule.target_id == target_id)
    if status is not None:
        query = query.where(Schedule.status == status)
        count_query = count_query.where(Schedule.status == status)

    total = (await db.execute(count_query)).scalar_one()

    result = await db.execute(
        query.order_by(Schedule.created_at.desc()).offset(offset).limit(limit)
    )
    schedules = result.scalars().all()

    return list(schedules), total


async def update_schedule(
    db: AsyncSession,
    schedule: Schedule,
    data: ScheduleUpdate,
) -> Schedule:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(schedule, field, value)

    await db.commit()
    await db.refresh(schedule)
    return schedule


async def delete_schedule(db: AsyncSession, schedule: Schedule) -> None:
    await db.delete(schedule)
    await db.commit()