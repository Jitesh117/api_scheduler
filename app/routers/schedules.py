from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.crud import schedules as crud
from app.db import get_db
from app.schemas.schedules import (
    ScheduleCreate,
    ScheduleListResponse,
    ScheduleResponse,
    ScheduleUpdate,
)
from app.models import ScheduleStatus, Target

router = APIRouter(prefix="/schedules", tags=["schedules"])


async def get_schedule_or_404(schedule_id: int, db: AsyncSession = Depends(get_db)):
    schedule = await crud.get_schedule(db, schedule_id)
    if not schedule:
        raise HTTPException(status_code=404, detail=f"Schedule {schedule_id} not found")
    return schedule


@router.post(
    "",
    response_model=ScheduleResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new schedule",
)
async def create_schedule(data: ScheduleCreate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Target).where(Target.id == data.target_id))
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail=f"Target {data.target_id} not found")
    return await crud.create_schedule(db, data)


@router.get(
    "",
    response_model=ScheduleListResponse,
    summary="List all schedules (paginated)",
)
async def list_schedules(
    page: int = Query(default=1, ge=1, description="Page number"),
    limit: int = Query(default=20, ge=1, le=100, description="Items per page"),
    target_id: int | None = Query(default=None, description="Filter by target ID"),
    status: ScheduleStatus | None = Query(default=None, description="Filter by status"),
    db: AsyncSession = Depends(get_db),
):
    items, total = await crud.list_schedules(db, page=page, limit=limit, target_id=target_id, status=status)
    return {"items": items, "total": total, "page": page, "limit": limit}


@router.get(
    "/{schedule_id}",
    response_model=ScheduleResponse,
    summary="Get a single schedule by ID",
)
async def get_schedule(schedule=Depends(get_schedule_or_404)):
    return schedule


@router.patch(
    "/{schedule_id}",
    response_model=ScheduleResponse,
    summary="Partially update a schedule",
)
async def update_schedule(
    data: ScheduleUpdate,
    schedule=Depends(get_schedule_or_404),
    db: AsyncSession = Depends(get_db),
):
    return await crud.update_schedule(db, schedule, data)


@router.delete(
    "/{schedule_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a schedule",
)
async def delete_schedule(
    schedule=Depends(get_schedule_or_404),
    db: AsyncSession = Depends(get_db),
):
    await crud.delete_schedule(db, schedule)