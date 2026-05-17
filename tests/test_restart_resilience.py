"""Test: Handles server restarts gracefully
(schedules should not be lost or duplicated)

These tests verify that:
1. Schedules persist in DB across simulated restarts
2. Due schedules are picked up immediately after restart
3. Runs created before restart are not duplicated
4. next_run_at is correctly advanced so no duplicate fires
5. COMPLETED schedules stay COMPLETED after restart
6. PAUSED schedules stay PAUSED after restart
"""
import asyncio
from datetime import datetime, timezone, timedelta

import pytest
from sqlalchemy import select

from app.models import Run, Schedule, RunStatus, ScheduleStatus
from app.scheduler.loop import _process_tick
from tests.conftest import make_target, make_schedule, make_run


def utcnow():
    return datetime.now(timezone.utc)


class TestRestartResilience:

    async def test_due_schedule_persists_after_simulated_restart(self, db):
        """A schedule due before restart should be picked up on first tick after restart."""
        target = await make_target(db)
        schedule = await make_schedule(
            db, target,
            interval_seconds=10,
            next_run_at=utcnow() - timedelta(seconds=30),
        )
        await db.commit()

        pending_run_ids = await _process_tick(utcnow())

        assert schedule.id is not None
        result = await db.execute(select(Run).where(Run.schedule_id == schedule.id))
        runs = result.scalars().all()

        assert len(runs) == 1, "Overdue schedule should fire exactly once after restart"
        assert runs[0].status == RunStatus.PENDING

    async def test_next_run_at_advances_after_restart(self, db):
        """After a tick processes an overdue schedule, next_run_at must be in the future."""
        target = await make_target(db)
        schedule = await make_schedule(
            db, target,
            interval_seconds=10,
            next_run_at=utcnow() - timedelta(minutes=5),
        )
        await db.commit()

        tick_time = utcnow()
        await _process_tick(tick_time)

        await db.refresh(schedule)
        assert schedule.next_run_at > tick_time, (
            "next_run_at must be in the future after processing"
        )

    async def test_no_duplicate_runs_after_restart(self, db):
        """If a run was already created before the simulated restart, no duplicate should be created."""
        target = await make_target(db)
        now = utcnow()

        schedule = await make_schedule(
            db, target,
            interval_seconds=60,
            next_run_at=now - timedelta(seconds=10),
        )
        await db.commit()

        await _process_tick(now)
        await _process_tick(now)

        result = await db.execute(select(Run).where(Run.schedule_id == schedule.id))
        runs = result.scalars().all()

        assert len(runs) == 1, (
            "Second tick should NOT create a duplicate run"
        )

    async def test_paused_schedule_stays_paused_after_restart(self, db):
        """A PAUSED schedule must not fire after restart."""
        target = await make_target(db)
        schedule = await make_schedule(
            db, target,
            interval_seconds=10,
            status=ScheduleStatus.PAUSED,
            next_run_at=utcnow() - timedelta(minutes=10),
        )
        await db.commit()

        await _process_tick(utcnow())

        result = await db.execute(select(Run).where(Run.schedule_id == schedule.id))
        runs = result.scalars().all()

        assert len(runs) == 0, "PAUSED schedule must never fire"

        await db.refresh(schedule)
        assert schedule.status == ScheduleStatus.PAUSED

    async def test_completed_schedule_stays_completed_after_restart(self, db):
        """A COMPLETED schedule must not fire after restart."""
        target = await make_target(db)
        schedule = await make_schedule(
            db, target,
            interval_seconds=10,
            status=ScheduleStatus.COMPLETED,
            next_run_at=utcnow() - timedelta(minutes=10),
        )
        await db.commit()

        await _process_tick(utcnow())

        result = await db.execute(select(Run).where(Run.schedule_id == schedule.id))
        runs = result.scalars().all()

        assert len(runs) == 0, "COMPLETED schedule must never fire"

    async def test_multiple_overdue_schedules_all_fire_after_restart(self, db):
        """If many schedules are overdue at restart time, all of them should fire."""
        target = await make_target(db)
        schedules = []

        for i in range(5):
            s = await make_schedule(
                db, target,
                interval_seconds=60,
                next_run_at=utcnow() - timedelta(minutes=i + 1),
            )
            schedules.append(s)

        await db.commit()

        await _process_tick(utcnow())

        for s in schedules:
            result = await db.execute(select(Run).where(Run.schedule_id == s.id))
            runs = result.scalars().all()
            assert len(runs) == 1, f"Schedule {s.id} should have exactly one run after restart"

    async def test_schedule_with_ends_at_in_past_does_not_fire(self, db):
        """If ends_at has already passed at restart time, the schedule should not fire."""
        target = await make_target(db)
        past = utcnow() - timedelta(hours=1)

        schedule = await make_schedule(
            db, target,
            interval_seconds=10,
            next_run_at=past - timedelta(minutes=5),
            ends_at=past,
        )
        await db.commit()

        await _process_tick(utcnow())

        result = await db.execute(select(Run).where(Run.schedule_id == schedule.id))
        runs = result.scalars().all()

        assert len(runs) == 0, (
            "Schedule whose ends_at has passed should never fire"
        )