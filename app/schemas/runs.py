from datetime import datetime
from typing import Optional
from pydantic import BaseModel, computed_field
from app.models import RunStatus, ErrorClass


class AttemptResponse(BaseModel):
    id: int
    run_id: int
    attempt_number: int
    status: RunStatus
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    latency_ms: Optional[int]
    response_status_code: Optional[int]
    response_size_bytes: Optional[int]
    error_class: Optional[ErrorClass]
    error_detail: Optional[str]

    model_config = {"from_attributes": True}


class RunSummary(BaseModel):
    """
    Lightweight run shape for list responses.
    No attempts included — keeps list queries fast.
    """
    id: int
    schedule_id: int
    status: RunStatus
    scheduled_at: datetime
    started_at: Optional[datetime]
    ended_at: Optional[datetime]
    latency_ms: Optional[int]
    response_status_code: Optional[int]
    response_size_bytes: Optional[int]
    error_class: Optional[ErrorClass]
    error_detail: Optional[str]
    created_at: datetime

    model_config = {"from_attributes": True}


class RunDetail(RunSummary):
    """
    Full run shape for GET /runs/{id}.
    Includes attempt history.
    """
    attempts: list[AttemptResponse] = []

    @computed_field
    @property
    def total_attempts(self) -> int:
        return len(self.attempts)


class RunListResponse(BaseModel):
    items: list[RunSummary]
    total: int
    page: int
    limit: int