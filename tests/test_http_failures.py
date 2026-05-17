"""Test: Works correctly when targets are slow, unresponsive, or return errors

These tests use httpx MockTransport to simulate various failure modes
without needing a real HTTP server.
"""
import asyncio
from datetime import datetime, timezone, timedelta
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy import select

from app.models import Run, Attempt, RunStatus, ErrorClass
from app.scheduler.worker import execute_run
from tests.conftest import make_target, make_schedule, make_run


def utcnow():
    return datetime.now(timezone.utc)


def make_mock_response(status_code: int, content: bytes = b"ok") -> httpx.Response:
    return httpx.Response(status_code=status_code, content=content)


class TestSlowTargets:

    async def test_connect_timeout_classified_correctly(self, db):
        """When target doesn't respond to TCP connect within timeout, run should be TIMED_OUT."""
        target = await make_target(
            db,
            timeout_connect_seconds=0.1,
            timeout_read_seconds=0.1,
            timeout_total_seconds=0.5,
        )
        schedule = await make_schedule(db, target)
        run = await make_run(db, schedule, status=RunStatus.PENDING)
        await db.commit()

        with patch("app.scheduler.worker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.request = AsyncMock(
                side_effect=httpx.ConnectTimeout("connection timed out")
            )
            mock_client_cls.return_value = mock_client

            await execute_run(run.id)

        await db.refresh(run)
        assert run.status == RunStatus.TIMED_OUT
        assert run.error_class == ErrorClass.TIMEOUT

    async def test_read_timeout_after_connect(self, db):
        """When target connects but stops sending data mid-response, run should be TIMED_OUT."""
        target = await make_target(db, timeout_read_seconds=0.1)
        schedule = await make_schedule(db, target)
        run = await make_run(db, schedule)
        await db.commit()

        with patch("app.scheduler.worker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.request = AsyncMock(
                side_effect=httpx.ReadTimeout("read timed out")
            )
            mock_client_cls.return_value = mock_client

            await execute_run(run.id)

        await db.refresh(run)
        assert run.status == RunStatus.TIMED_OUT
        assert run.error_class == ErrorClass.TIMEOUT

    async def test_slow_target_retried_and_succeeds(self, db):
        """When first attempt times out but retry succeeds, Run should be SUCCESS."""
        target = await make_target(db)
        schedule = await make_schedule(db, target)
        run = await make_run(db, schedule)
        await db.commit()

        call_count = 0

        async def slow_then_fast(*args, **kwargs):
            nonlocal call_count
            call_count += 1
            if call_count == 1:
                raise httpx.ReadTimeout("first attempt timed out")
            return make_mock_response(200, b'{"ok": true}')

        with patch("app.scheduler.worker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.request = slow_then_fast
            mock_client_cls.return_value = mock_client

            with patch("app.scheduler.worker.asyncio.sleep", return_value=None):
                await execute_run(run.id)

        await db.refresh(run)
        assert run.status == RunStatus.SUCCESS, "Should succeed after retry"

        result = await db.execute(select(Attempt).where(Attempt.run_id == run.id))
        attempts = result.scalars().all()
        assert len(attempts) == 2
        assert attempts[0].error_class == ErrorClass.TIMEOUT
        assert attempts[1].status == RunStatus.SUCCESS

    async def test_slow_target_exhausts_retries(self, db):
        """When both attempts timeout, Run should be TIMED_OUT."""
        target = await make_target(db)
        schedule = await make_schedule(db, target)
        run = await make_run(db, schedule)
        await db.commit()

        with patch("app.scheduler.worker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.request = AsyncMock(
                side_effect=httpx.ConnectTimeout("always times out")
            )
            mock_client_cls.return_value = mock_client

            with patch("app.scheduler.worker.asyncio.sleep", return_value=None):
                await execute_run(run.id)

        await db.refresh(run)
        assert run.status == RunStatus.TIMED_OUT

        result = await db.execute(select(Attempt).where(Attempt.run_id == run.id))
        attempts = result.scalars().all()
        assert len(attempts) == 2


class TestErrorResponses:

    async def test_dns_failure_not_retried(self, db):
        """DNS failures should not be retried."""
        target = await make_target(db)
        schedule = await make_schedule(db, target)
        run = await make_run(db, schedule)
        await db.commit()

        with patch("app.scheduler.worker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.request = AsyncMock(
                side_effect=httpx.ConnectError("Name or service not known")
            )
            mock_client_cls.return_value = mock_client

            await execute_run(run.id)

        await db.refresh(run)
        assert run.status == RunStatus.FAILED
        assert run.error_class == ErrorClass.DNS_ERROR

        result = await db.execute(select(Attempt).where(Attempt.run_id == run.id))
        attempts = result.scalars().all()
        assert len(attempts) == 1, "DNS error should NOT be retried"

    async def test_4xx_not_retried(self, db):
        """Client errors (4xx) are not retried."""
        target = await make_target(db)
        schedule = await make_schedule(db, target)
        run = await make_run(db, schedule)
        await db.commit()

        with patch("app.scheduler.worker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.request = AsyncMock(
                return_value=make_mock_response(404)
            )
            mock_client_cls.return_value = mock_client

            await execute_run(run.id)

        await db.refresh(run)
        assert run.status == RunStatus.FAILED
        assert run.error_class == ErrorClass.CLIENT_ERROR

        result = await db.execute(select(Attempt).where(Attempt.run_id == run.id))
        attempts = result.scalars().all()
        assert len(attempts) == 1, "4xx should NOT be retried"

    async def test_5xx_is_retried(self, db):
        """Server errors (5xx) are retried once."""
        target = await make_target(db)
        schedule = await make_schedule(db, target)
        run = await make_run(db, schedule)
        await db.commit()

        with patch("app.scheduler.worker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.request = AsyncMock(
                return_value=make_mock_response(503)
            )
            mock_client_cls.return_value = mock_client

            with patch("app.scheduler.worker.asyncio.sleep", return_value=None):
                await execute_run(run.id)

        await db.refresh(run)
        assert run.status == RunStatus.FAILED
        assert run.error_class == ErrorClass.SERVER_ERROR

        result = await db.execute(select(Attempt).where(Attempt.run_id == run.id))
        attempts = result.scalars().all()
        assert len(attempts) == 2, "5xx should be retried once"

    async def test_5xx_then_success(self, db):
        """When first attempt returns 5xx but retry succeeds, Run should end as SUCCESS."""
        target = await make_target(db)
        schedule = await make_schedule(db, target)
        run = await make_run(db, schedule)
        await db.commit()

        responses = [make_mock_response(500), make_mock_response(200, b"ok")]
        response_iter = iter(responses)

        with patch("app.scheduler.worker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.request = AsyncMock(side_effect=lambda *a, **kw: next(response_iter))
            mock_client_cls.return_value = mock_client

            with patch("app.scheduler.worker.asyncio.sleep", return_value=None):
                await execute_run(run.id)

        await db.refresh(run)
        assert run.status == RunStatus.SUCCESS
        assert run.response_status_code == 200

    async def test_response_metadata_captured(self, db):
        """On successful response, all metadata should be stored."""
        target = await make_target(db)
        schedule = await make_schedule(db, target)
        run = await make_run(db, schedule)
        await db.commit()

        response_body = b'{"result": "success"}'

        with patch("app.scheduler.worker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.request = AsyncMock(
                return_value=make_mock_response(200, response_body)
            )
            mock_client_cls.return_value = mock_client

            await execute_run(run.id)

        await db.refresh(run)
        assert run.status == RunStatus.SUCCESS
        assert run.response_status_code == 200
        assert run.response_size_bytes == len(response_body)
        assert run.latency_ms is not None
        assert run.ended_at is not None

    async def test_error_detail_captured(self, db):
        """error_detail should contain the exception string for debugging."""
        target = await make_target(db)
        schedule = await make_schedule(db, target)
        run = await make_run(db, schedule)
        await db.commit()

        with patch("app.scheduler.worker.httpx.AsyncClient") as mock_client_cls:
            mock_client = AsyncMock()
            mock_client.__aenter__ = AsyncMock(return_value=mock_client)
            mock_client.__aexit__ = AsyncMock(return_value=None)
            mock_client.request = AsyncMock(
                side_effect=httpx.ConnectError("Name or service not known: api.nonexistent.internal")
            )
            mock_client_cls.return_value = mock_client

            await execute_run(run.id)

        await db.refresh(run)
        assert run.error_detail is not None
        assert "nonexistent" in run.error_detail or "ConnectError" in run.error_detail