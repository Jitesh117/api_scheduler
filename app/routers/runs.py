from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.crud import runs as crud
from app.db import get_db
from app.models import RunStatus
from app.schemas.runs import RunDetail, RunListResponse, RunSummary

router = APIRouter(prefix="/runs", tags=["runs"])


@router.get(
    "",
    response_model=RunListResponse,
    summary="List runs with optional filters",
)
async def list_runs(
    schedule_id: Optional[int] = Query(None, description="Filter by schedule ID"),
    status: Optional[RunStatus] = Query(None, description="Filter by run status"),
    from_time: Optional[datetime] = Query(None, description="Filter runs created after this time (ISO 8601)"),
    to_time: Optional[datetime] = Query(None, description="Filter runs created before this time (ISO 8601)"),
    page: int = Query(1, ge=1, description="Page number"),
    limit: int = Query(20, ge=1, le=100, description="Items per page"),
    db: AsyncSession = Depends(get_db),
):
    items, total = await crud.list_runs(
        db,
        schedule_id=schedule_id,
        status=status,
        from_time=from_time,
        to_time=to_time,
        page=page,
        limit=limit,
    )
    return RunListResponse(items=items, total=total, page=page, limit=limit)


@router.get(
    "/{run_id}",
    response_model=RunDetail,
    summary="Get a single run with full attempt history",
)
async def get_run(
    run_id: int,
    db: AsyncSession = Depends(get_db),
):
    run = await crud.get_run(db, run_id)
    if not run:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Run {run_id} not found",
        )
    return run