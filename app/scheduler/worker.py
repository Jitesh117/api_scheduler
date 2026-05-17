import asyncio
import logging
from datetime import datetime, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db import AsyncSessionLocal
from app.models import Run, RunStatus, Schedule, Target, ErrorClass
from app.crud.runs import mark_run_running, mark_run_complete, create_attempt
from app.scheduler.classifier import (
    classify_exception,
    classify_status_code,
    error_class_to_run_status,
    is_retryable,
)
from settings import settings

logger = logging.getLogger(__name__)

_semaphore: asyncio.Semaphore | None = None


def get_semaphore() -> asyncio.Semaphore:
    global _semaphore
    if _semaphore is None:
        _semaphore = asyncio.Semaphore(settings.max_concurrent_workers)
    return _semaphore


MAX_ATTEMPTS = 2
RETRY_DELAY_S = 2.0


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


async def execute_run(run_id: int) -> None:
    async with get_semaphore():
        try:
            await _run_with_session(run_id)
        except Exception as exc:
            logger.exception(f"Unhandled error in execute_run for run {run_id}: {exc}")


async def _run_with_session(run_id: int) -> None:
    async with AsyncSessionLocal() as db:
        await _execute(db, run_id)


async def _execute(db: AsyncSession, run_id: int) -> None:
    run = await _get_run(db, run_id)

    if run is None:
        logger.error(f"Run {run_id} not found — was it deleted before worker started?")
        return

    if run.status != RunStatus.PENDING:
        logger.warning(
            f"Run {run_id} expected PENDING, got {run.status} — "
            f"possible duplicate dispatch, skipping"
        )
        return

    target = await _get_target_for_run(db, run)

    if target is None:
        logger.error(f"Target not found for run {run_id} — schedule or target deleted")
        await mark_run_complete(
            db, run,
            status=RunStatus.FAILED,
            error_class=ErrorClass.CONNECTION_ERROR,
            error_detail="Target not found — schedule or target was deleted",
        )
        return

    try:
        run = await mark_run_running(db, run)
    except Exception as exc:
        logger.error(f"Failed to mark run {run_id} as RUNNING: {exc}")
        return

    attempt_number = 1
    final_result = None

    while attempt_number <= MAX_ATTEMPTS:
        logger.info(f"Run {run_id} — attempt {attempt_number}/{MAX_ATTEMPTS}")

        result = await _fire_request(target)
        final_result = result

        await create_attempt(
            db,
            run_id=run_id,
            attempt_number=attempt_number,
            status=result["status"],
            started_at=result["started_at"],
            ended_at=result["ended_at"],
            latency_ms=result["latency_ms"],
            response_status_code=result["response_status_code"],
            response_size_bytes=result["response_size_bytes"],
            error_class=result["error_class"],
            error_detail=result["error_detail"],
        )

        if result["status"] == RunStatus.SUCCESS:
            break

        error_class = result["error_class"]

        if not is_retryable(error_class):
            logger.info(
                f"Run {run_id} attempt {attempt_number} — "
                f"non-retryable error {error_class}, not retrying"
            )
            break

        if attempt_number == MAX_ATTEMPTS:
            logger.info(f"Run {run_id} — exhausted {MAX_ATTEMPTS} attempts")
            break

        logger.info(
            f"Run {run_id} attempt {attempt_number} failed with "
            f"{error_class} — retrying in {RETRY_DELAY_S}s"
        )
        await asyncio.sleep(RETRY_DELAY_S)
        attempt_number += 1

    await db.refresh(run)
    if run.status != RunStatus.RUNNING:
        logger.warning(
            f"Run {run_id} status changed to {run.status} while worker was in flight "
            f"(likely reaped) — discarding result"
        )
        return

    if final_result["status"] == RunStatus.SUCCESS:
        terminal_status = RunStatus.SUCCESS
    else:
        terminal_status = error_class_to_run_status(final_result["error_class"])

    await mark_run_complete(
        db, run,
        status=terminal_status,
        latency_ms=final_result["latency_ms"],
        response_status_code=final_result["response_status_code"],
        response_size_bytes=final_result["response_size_bytes"],
        error_class=final_result["error_class"],
        error_detail=final_result["error_detail"],
    )

    logger.info(f"Run {run_id} completed with status {terminal_status}")


async def _fire_request(target: Target) -> dict:
    started_at = utcnow()

    try:
        timeout = httpx.Timeout(
            connect=target.timeout_connect_seconds,
            read=target.timeout_read_seconds,
            write=target.timeout_connect_seconds,
            pool=target.timeout_total_seconds,
        )

        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.request(
                method=target.method.value,
                url=target.url,
                headers=target.headers or {},
                json=target.body,
            )

        ended_at = utcnow()
        latency_ms = int((ended_at - started_at).total_seconds() * 1000)
        error_class = classify_status_code(response.status_code)

        if error_class is None:
            return {
                "status": RunStatus.SUCCESS,
                "started_at": started_at,
                "ended_at": ended_at,
                "latency_ms": latency_ms,
                "response_status_code": response.status_code,
                "response_size_bytes": len(response.content),
                "error_class": None,
                "error_detail": None,
            }
        else:
            return {
                "status": RunStatus.FAILED,
                "started_at": started_at,
                "ended_at": ended_at,
                "latency_ms": latency_ms,
                "response_status_code": response.status_code,
                "response_size_bytes": len(response.content),
                "error_class": error_class,
                "error_detail": f"HTTP {response.status_code}",
            }

    except Exception as exc:
        ended_at = utcnow()
        latency_ms = int((ended_at - started_at).total_seconds() * 1000)
        error_class = classify_exception(exc)

        return {
            "status": RunStatus.TIMED_OUT if error_class == ErrorClass.TIMEOUT else RunStatus.FAILED,
            "started_at": started_at,
            "ended_at": ended_at,
            "latency_ms": latency_ms,
            "response_status_code": None,
            "response_size_bytes": None,
            "error_class": error_class,
            "error_detail": f"{type(exc).__name__}: {exc}",
        }


async def _get_run(db: AsyncSession, run_id: int) -> Run | None:
    result = await db.execute(select(Run).where(Run.id == run_id))
    return result.scalar_one_or_none()


async def _get_target_for_run(db: AsyncSession, run: Run) -> Target | None:
    result = await db.execute(
        select(Target)
        .join(Schedule, Schedule.target_id == Target.id)
        .where(Schedule.id == run.schedule_id)
    )
    return result.scalar_one_or_none()