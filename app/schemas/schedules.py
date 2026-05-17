from datetime import datetime
from typing import Optional
from pydantic import BaseModel, Field
from app.models import ScheduleStatus


class ScheduleBase(BaseModel):
    target_id: int = Field(..., description="ID of the target to schedule")
    interval_seconds: int = Field(..., gt=0, description="Seconds between runs")
    duration_seconds: Optional[int] = Field(None, ge=1, description="Total duration in seconds (null = forever)")
    next_run_at: Optional[datetime] = Field(None, description="First run time (default: now)")
    ends_at: Optional[datetime] = Field(None, description="Stop running after this time")


class ScheduleCreate(ScheduleBase):
    pass


class ScheduleUpdate(BaseModel):
    interval_seconds: Optional[int] = Field(None, gt=0)
    duration_seconds: Optional[int] = Field(None, ge=1)
    next_run_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    status: Optional[ScheduleStatus] = None


class ScheduleResponse(ScheduleBase):
    id: int
    status: ScheduleStatus
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ScheduleListResponse(BaseModel):
    items: list[ScheduleResponse]
    total: int
    page: int
    limit: int