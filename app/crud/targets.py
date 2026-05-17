from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Target
from app.schemas.targets import TargetCreate, TargetUpdate


async def create_target(db: AsyncSession, data: TargetCreate) -> Target:
    target = Target(**data.model_dump())
    db.add(target)
    await db.commit()
    await db.refresh(target)
    return target


async def get_target(db: AsyncSession, target_id: int) -> Target | None:
    result = await db.execute(
        select(Target).where(Target.id == target_id)
    )
    return result.scalar_one_or_none()


async def list_targets(
    db: AsyncSession,
    page: int = 1,
    limit: int = 20,
) -> tuple[list[Target], int]:
    offset = (page - 1) * limit

    count_result = await db.execute(select(func.count()).select_from(Target))
    total = count_result.scalar_one()

    result = await db.execute(
        select(Target)
        .order_by(Target.created_at.desc())
        .offset(offset)
        .limit(limit)
    )
    targets = result.scalars().all()

    return list(targets), total


async def update_target(
    db: AsyncSession,
    target: Target,
    data: TargetUpdate,
) -> Target:
    update_data = data.model_dump(exclude_unset=True)
    for field, value in update_data.items():
        setattr(target, field, value)

    await db.commit()
    await db.refresh(target)
    return target


async def delete_target(db: AsyncSession, target: Target) -> None:
    await db.delete(target)
    await db.commit()