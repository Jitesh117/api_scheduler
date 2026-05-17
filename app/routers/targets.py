from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.crud import targets as crud
from app.db import get_db
from app.schemas.targets import (
    TargetCreate,
    TargetListResponse,
    TargetResponse,
    TargetUpdate,
)

router = APIRouter(prefix="/targets", tags=["targets"])



async def get_target_or_404(
    target_id: int,
    db: AsyncSession = Depends(get_db),
):
    target = await crud.get_target(db, target_id)
    if not target:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Target {target_id} not found",
        )
    return target



@router.post(
    "",
    response_model=TargetResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new HTTP target",
)
async def create_target(
    data: TargetCreate,
    db: AsyncSession = Depends(get_db),
):
    return await crud.create_target(db, data)


@router.get(
    "",
    response_model=TargetListResponse,
    summary="List all targets (paginated)",
)
async def list_targets(
    page:  int = Query(default=1,  ge=1,          description="Page number"),
    limit: int = Query(default=20, ge=1, le=100,  description="Items per page"),
    db: AsyncSession = Depends(get_db),
):
    items, total = await crud.list_targets(db, page=page, limit=limit)
    return TargetListResponse(items=items, total=total, page=page, limit=limit)


@router.get(
    "/{target_id}",
    response_model=TargetResponse,
    summary="Get a single target by ID",
)
async def get_target(target=Depends(get_target_or_404)):
    return target


@router.patch(
    "/{target_id}",
    response_model=TargetResponse,
    summary="Partially update a target",
)
async def update_target(
    data: TargetUpdate,
    target=Depends(get_target_or_404),
    db: AsyncSession = Depends(get_db),
):
    return await crud.update_target(db, target, data)


@router.delete(
    "/{target_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Delete a target",
)
async def delete_target(
    target=Depends(get_target_or_404),
    db: AsyncSession = Depends(get_db),
):
    await crud.delete_target(db, target)