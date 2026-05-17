import asyncio
import logging
from datetime import datetime, timezone, timedelta

from sqlalchemy import update, select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import AsyncSessionLocal
from app.models import Run, RunStatus, ErrorClass
from settings import settings

logger = logging.getLogger(__name__)


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def reaper_loop() -> None:
    logger.info(
        f"Reaper loop starting — "
        f"interval={settings.scheduler_reaper_interval_seconds}s "
        f"threshold={settings.scheduler_stuck_run_timeout_minutes}m"
    )

    while True:
        try:
            await _reap(utcnow())
        except Exception as exc:
            logger.exception(f"Reaper tick failed: {exc}")

        await asyncio.sleep(settings.scheduler_reaper_interval_seconds)


async def _reap(now: datetime) -> None:
    async with AsyncSessionLocal() as db:
        try:
            stuck_running = await _reap_stuck_running(db, now)
            stuck_pending = await _reap_stuck_pending(db, now)
            await db.commit()

            if stuck_running or stuck_pending:
                logger.warning(
                    f"Reaper cleaned up {stuck_running} stuck RUNNING run(s) "
                    f"and {stuck_pending} stuck PENDING run(s)"
                )
        except Exception:
            await db.rollback()
            raise


async def _reap_stuck_running(db: AsyncSession, now: datetime) -> int:
    threshold = now - timedelta(minutes=settings.scheduler_stuck_run_timeout_minutes)

    result = await db.execute(
        update(Run)
        .where(Run.status == RunStatus.RUNNING)
        .where(Run.started_at < threshold)
        .values(
            status=RunStatus.FAILED,
            error_class=ErrorClass.WORKER_CRASH,
            error_detail="Run exceeded max duration — likely worker crash or unhandled exception",
            ended_at=now,
        )
        .returning(Run.id)
    )
    reaped_ids = result.scalars().all()

    if reaped_ids:
        logger.warning(f"Reaped {len(reaped_ids)} stuck RUNNING run(s): {list(reaped_ids)}")

    return len(reaped_ids)


async def _reap_stuck_pending(db: AsyncSession, now: datetime) -> int:
    threshold = now - timedelta(minutes=settings.scheduler_stuck_run_timeout_minutes)

    result = await db.execute(
        update(Run)
        .where(Run.status == RunStatus.PENDING)
        .where(Run.created_at < threshold)
        .values(
            status=RunStatus.FAILED,
            error_class=ErrorClass.WORKER_CRASH,
            error_detail="Run was never picked up by a worker — possible dispatch failure",
            ended_at=now,
        )
        .returning(Run.id)
    )
    reaped_ids = result.scalars().all()

    if reaped_ids:
        logger.warning(f"Reaped {len(reaped_ids)} stuck PENDING run(s): {list(reaped_ids)}")

    return len(reaped_ids)