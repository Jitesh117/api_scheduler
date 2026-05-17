import asyncio
import logging
from datetime import datetime, timezone, timedelta

from sqlalchemy import select, exists
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import AsyncSessionLocal
from app.models import Run, Schedule, ScheduleStatus, RunStatus
from app.crud.runs import create_run
from app.scheduler.worker import execute_run
from settings import settings

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def scheduler_loop() -> None:
    logger.info(
        f"Scheduler loop starting — "
        f"poll_interval={settings.scheduler_poll_interval_seconds}s "
        f"batch_size={settings.scheduler_batch_size}"
    )

    while True:
        tick_start = utcnow()

        try:
            pending_run_ids = await _process_tick(tick_start)

            for run_id in pending_run_ids:
                asyncio.create_task(execute_run(run_id))

            if pending_run_ids:
                logger.info(f"Tick dispatched {len(pending_run_ids)} run(s)")

        except Exception as exc:
            logger.exception(f"Scheduler tick failed: {exc}")

        tick_duration = (utcnow() - tick_start).total_seconds()
        sleep_for = max(0.0, settings.scheduler_poll_interval_seconds - tick_duration)
        await asyncio.sleep(sleep_for)


async def _process_tick(tick_start: datetime) -> list[int]:
    async with AsyncSessionLocal() as db:
        try:
            pending_run_ids = await _process_due_schedules(db, tick_start)
            await db.commit()
            return pending_run_ids
        except Exception:
            await db.rollback()
            raise


async def _process_due_schedules(db: AsyncSession, tick_start: datetime) -> list[int]:
    due_schedules = await _fetch_due_schedules(db, tick_start)

    if not due_schedules:
        return []

    logger.debug(f"Tick found {len(due_schedules)} due schedule(s)")

    pending_run_ids: list[int] = []

    for schedule in due_schedules:
        try:
            run_id = await _process_single_schedule(db, schedule, tick_start)
            if run_id is not None:
                pending_run_ids.append(run_id)
        except Exception as exc:
            logger.error(
                f"Failed processing schedule {schedule.id}: {exc} — "
                f"will retry next tick"
            )
            continue

    return pending_run_ids


async def _process_single_schedule(
    db: AsyncSession,
    schedule: Schedule,
    tick_start: datetime,
) -> int | None:
    is_overlapping = await _has_running_run(db, schedule.id)

    if is_overlapping:
        logger.info(
            f"Schedule {schedule.id} — previous run still RUNNING, "
            f"creating SKIPPED run"
        )
        await _check_skip_rate(db, schedule.id)

    run_status = RunStatus.SKIPPED if is_overlapping else RunStatus.PENDING

    run = await create_run(
        db,
        schedule_id=schedule.id,
        scheduled_at=tick_start,
        status=run_status,
    )
    await db.flush()

    schedule.next_run_at = tick_start + timedelta(seconds=schedule.interval_seconds)

    if schedule.ends_at and schedule.next_run_at >= schedule.ends_at:
        logger.info(f"Schedule {schedule.id} — next_run_at ({schedule.next_run_at}) >= ends_at ({schedule.ends_at}), marking COMPLETED")
        schedule.status = ScheduleStatus.COMPLETED

    return run.id if not is_overlapping else None


async def _fetch_due_schedules(db: AsyncSession, now: datetime) -> list[Schedule]:
    result = await db.execute(
        select(Schedule)
        .where(Schedule.status == ScheduleStatus.ACTIVE)
        .where(
            (Schedule.next_run_at <= now) |
            ((Schedule.ends_at != None) & (Schedule.ends_at <= now))
        )
        .limit(settings.scheduler_batch_size)
        .with_for_update(skip_locked=True)
    )
    return list(result.scalars().all())


async def _has_running_run(db: AsyncSession, schedule_id: int) -> bool:
    result = await db.execute(
        select(
            exists().where(
                Run.schedule_id == schedule_id,
                Run.status == RunStatus.RUNNING,
            )
        )
    )
    return result.scalar()


async def _check_skip_rate(db: AsyncSession, schedule_id: int) -> None:
    from sqlalchemy import func
    from datetime import timedelta

    window_start = utcnow() - timedelta(minutes=5)

    result = await db.execute(
        select(func.count())
        .select_from(Run)
        .where(Run.schedule_id == schedule_id)
        .where(Run.status == RunStatus.SKIPPED)
        .where(Run.created_at >= window_start)
    )
    skip_count = result.scalar_one()

    if skip_count >= settings.scheduler_skip_rate_warn_threshold:
        logger.warning(
            f"Schedule {schedule_id} has skipped {skip_count} times in the last 5 minutes. "
            f"Consider increasing interval_seconds or checking target response time."
        )