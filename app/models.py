import enum
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    BigInteger,
    DateTime,
    Enum,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from sqlalchemy.sql import func



def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class HttpMethod(str, enum.Enum):
    GET    = "GET"
    POST   = "POST"
    PUT    = "PUT"
    PATCH  = "PATCH"
    DELETE = "DELETE"


class ScheduleStatus(str, enum.Enum):
    ACTIVE    = "ACTIVE"
    PAUSED    = "PAUSED"
    COMPLETED = "COMPLETED"
    DELETED   = "DELETED"


class RunStatus(str, enum.Enum):
    PENDING   = "PENDING"
    RUNNING   = "RUNNING"
    SUCCESS   = "SUCCESS"
    FAILED    = "FAILED"
    TIMED_OUT = "TIMED_OUT"
    SKIPPED   = "SKIPPED"   


class ErrorClass(str, enum.Enum):
    TIMEOUT          = "TIMEOUT"
    DNS_ERROR        = "DNS_ERROR"
    CONNECTION_ERROR = "CONNECTION_ERROR"
    CLIENT_ERROR     = "CLIENT_ERROR"   
    SERVER_ERROR     = "SERVER_ERROR"   
    WORKER_CRASH     = "WORKER_CRASH"   



class Base(DeclarativeBase):
    pass



class Target(Base):
    """
    Defines WHAT request to send.
    Creating a target does not schedule anything.
    """
    __tablename__ = "targets"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    url:             Mapped[str]           = mapped_column(Text, nullable=False)
    method:          Mapped[HttpMethod]    = mapped_column(
                         Enum(HttpMethod, name="http_method"), nullable=False
                     )
    headers:         Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    body:            Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    timeout_connect_seconds: Mapped[float] = mapped_column(default=5.0,  nullable=False)
    timeout_read_seconds:    Mapped[float] = mapped_column(default=10.0, nullable=False)
    timeout_total_seconds:   Mapped[float] = mapped_column(default=30.0, nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False
    )

    schedules: Mapped[list["Schedule"]] = relationship(back_populates="target")



class Schedule(Base):
    """
    Defines WHEN a target should execute.
    The scheduler polls next_run_at to decide what to fire.
    """
    __tablename__ = "schedules"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    target_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("targets.id", ondelete="CASCADE"), nullable=False
    )

    interval_seconds:  Mapped[int]            = mapped_column(Integer, nullable=False)
    duration_seconds:  Mapped[Optional[int]]  = mapped_column(Integer, nullable=True)

    status:      Mapped[ScheduleStatus] = mapped_column(
                     Enum(ScheduleStatus, name="schedule_status"),
                     default=ScheduleStatus.ACTIVE, nullable=False
                 )
    next_run_at: Mapped[datetime] = mapped_column(
                     DateTime(timezone=True), nullable=False
                 )

    ends_at: Mapped[Optional[datetime]] = mapped_column(
                 DateTime(timezone=True), nullable=True
             )

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(),
        onupdate=func.now(), nullable=False
    )

    target: Mapped["Target"]     = relationship(back_populates="schedules")
    runs:   Mapped[list["Run"]]  = relationship(back_populates="schedule")

    __table_args__ = (
        Index("ix_schedules_next_run_at_status", "next_run_at", "status"),
    )



class Run(Base):
    """
    Represents ONE concrete execution occurrence of a schedule.
    A schedule with interval=10s creates one Run every 10 seconds.
    """
    __tablename__ = "runs"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    schedule_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("schedules.id", ondelete="CASCADE"), nullable=False
    )

    status: Mapped[RunStatus] = mapped_column(
        Enum(RunStatus, name="run_status"),
        default=RunStatus.PENDING, nullable=False
    )

    scheduled_at: Mapped[datetime]           = mapped_column(
                      DateTime(timezone=True), nullable=False
                  )

    started_at:   Mapped[Optional[datetime]] = mapped_column(
                      DateTime(timezone=True), nullable=True
                  )

    ended_at:     Mapped[Optional[datetime]] = mapped_column(
                      DateTime(timezone=True), nullable=True
                  )

    latency_ms:            Mapped[Optional[int]] = mapped_column(Integer,  nullable=True)
    response_status_code:  Mapped[Optional[int]] = mapped_column(Integer,  nullable=True)
    response_size_bytes:   Mapped[Optional[int]] = mapped_column(Integer,  nullable=True)

    error_class:  Mapped[Optional[ErrorClass]] = mapped_column(
                      Enum(ErrorClass, name="error_class"), nullable=True
                  )
    error_detail: Mapped[Optional[str]]        = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    schedule: Mapped["Schedule"]        = relationship(back_populates="runs")
    attempts: Mapped[list["Attempt"]]   = relationship(back_populates="run")

    __table_args__ = (
        Index("ix_runs_schedule_id_created_at", "schedule_id", "created_at"),
        Index("ix_runs_status_started_at", "status", "started_at"),
    )



class Attempt(Base):
    """
    Represents one actual HTTP execution attempt for a Run.
    A Run may have multiple Attempts if retries are configured.

    Example:
        Run #42
          Attempt 1 -> TIMED_OUT
          Attempt 2 -> SUCCESS
    """
    __tablename__ = "attempts"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)

    run_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("runs.id", ondelete="CASCADE"), nullable=False
    )

    attempt_number: Mapped[int] = mapped_column(Integer, nullable=False)

    status: Mapped[RunStatus] = mapped_column(
        Enum(RunStatus, name="run_status"),
        nullable=False
    )

    started_at: Mapped[Optional[datetime]] = mapped_column(
                    DateTime(timezone=True), nullable=True
                )
    ended_at:   Mapped[Optional[datetime]] = mapped_column(
                    DateTime(timezone=True), nullable=True
                )

    latency_ms:           Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response_status_code: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    response_size_bytes:  Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    error_class:  Mapped[Optional[ErrorClass]] = mapped_column(
                      Enum(ErrorClass, name="error_class"), nullable=True
                  )
    error_detail: Mapped[Optional[str]]        = mapped_column(Text, nullable=True)

    run: Mapped["Run"] = relationship(back_populates="attempts")

    __table_args__ = (
        Index("ix_attempts_run_id", "run_id"),
    )