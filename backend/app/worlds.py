"""World tiers, default worlds, and world creation."""

from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.analytics import record_operation
from app.models import GameWorld
from app.schemas import WorldCreate, WorldOut, WorldUpdate


WORLD_TIER_ORDER = {
    "small": 0,
    "large": 1,
    "immortal": 2,
    "upper": 3
}

WORLD_TIER_LABELS = {
    "small": "小世界",
    "large": "大世界",
    "immortal": "仙界",
    "upper": "上层位面"
}


@dataclass(frozen=True)
class DefaultWorld:
    """Identity and display data for one built-in world."""

    id: UUID
    tier: str
    name: str


DEFAULT_WORLDS = (
    DefaultWorld(
        id=UUID("00000000-0000-4000-8000-000000000001"),
        tier="small",
        name="青岚小世界"
    ),
    DefaultWorld(
        id=UUID("00000000-0000-4000-8000-000000000002"),
        tier="large",
        name="玄天大世界"
    ),
    DefaultWorld(
        id=UUID("00000000-0000-4000-8000-000000000003"),
        tier="immortal",
        name="太清仙界"
    ),
    DefaultWorld(
        id=UUID("00000000-0000-4000-8000-000000000004"),
        tier="upper",
        name="鸿蒙上界"
    )
)

DEFAULT_SMALL_WORLD_ID = DEFAULT_WORLDS[0].id


def ensure_default_worlds(session: Session) -> int:
    """
    @brief Create any missing built-in world records

    @param session Database session

    @return Number of newly created worlds
    """

    existing_ids = set(
        session.scalars(
            select(GameWorld.id).where(
                GameWorld.id.in_(
                    [world.id for world in DEFAULT_WORLDS]
                )
            )
        ).all()
    )
    created = 0
    for world in DEFAULT_WORLDS:
        if world.id in existing_ids:
            continue
        session.add(
            GameWorld(
                id=world.id,
                tier=world.tier,
                name=world.name
            )
        )
        created += 1
    if created:
        session.flush()
    return created


def world_to_response(world: GameWorld) -> WorldOut:
    """
    @brief Serialize one world

    @return World response
    """

    return WorldOut(
        id=world.id,
        tier=world.tier,
        name=world.name,
        created_at=world.created_at
    )


def list_worlds(session: Session) -> list[WorldOut]:
    """
    @brief List built-in and user-created worlds by tier

    @return Ordered worlds
    """

    if ensure_default_worlds(session):
        session.commit()
    worlds = session.scalars(
        select(GameWorld).order_by(
            GameWorld.created_at.asc(),
            GameWorld.name.asc()
        )
    ).all()
    worlds.sort(
        key=lambda world: (
            WORLD_TIER_ORDER.get(world.tier, 99),
            world.created_at,
            world.name
        )
    )
    return [world_to_response(world) for world in worlds]


def resolve_world_id(
    session: Session,
    world_id: UUID | None
) -> UUID:
    """
    @brief Resolve an optional world ID to an existing world

    @param session Database session
    @param world_id Requested world ID or None for the default small world

    @return Existing world ID
    """

    if world_id is None:
        if ensure_default_worlds(session):
            session.flush()
        return DEFAULT_SMALL_WORLD_ID

    exists = session.scalar(
        select(GameWorld.id).where(GameWorld.id == world_id)
    )
    if exists is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="世界不存在"
        )
    return world_id


def create_small_world(
    session: Session,
    payload: WorldCreate
) -> WorldOut:
    """
    @brief Create a new editable small world

    @param session Database session
    @param payload New world name

    @return Created world
    """

    name = payload.name.strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="世界名称不能为空"
        )
    duplicate = session.scalar(
        select(GameWorld.id).where(
            GameWorld.tier == "small",
            GameWorld.name == name
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="同名小世界已经存在"
        )

    world = GameWorld(
        tier="small",
        name=name
    )
    session.add(world)
    session.flush()
    record_operation(
        session=session,
        action="create",
        entity_type="world",
        entity_id=world.id,
        summary=f"新建小世界「{world.name}」",
        details={
            "changes": [
                {
                    "field": "世界名称",
                    "before": None,
                    "after": world.name
                },
                {
                    "field": "世界层级",
                    "before": None,
                    "after": "小世界"
                }
            ]
        }
    )
    session.commit()
    session.refresh(world)
    return world_to_response(world)


def rename_world(
    session: Session,
    world_id: UUID,
    payload: WorldUpdate
) -> WorldOut:
    """
    @brief Rename any existing world while preserving its tier

    @param session Database session
    @param world_id World identifier
    @param payload New world name

    @return Updated world
    """

    world = session.get(GameWorld, world_id)
    if world is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="世界不存在"
        )

    name = payload.name.strip()
    if not name:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="世界名称不能为空"
        )
    if name == world.name:
        return world_to_response(world)

    duplicate = session.scalar(
        select(GameWorld.id).where(
            GameWorld.tier == world.tier,
            GameWorld.name == name,
            GameWorld.id != world.id
        )
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"同名{WORLD_TIER_LABELS[world.tier]}已经存在"
        )

    before_name = world.name
    world.name = name
    record_operation(
        session=session,
        action="update",
        entity_type="world",
        entity_id=world.id,
        summary=f"世界「{before_name}」更名为「{world.name}」",
        details={
            "changes": [
                {
                    "field": "世界名称",
                    "before": before_name,
                    "after": world.name
                }
            ]
        }
    )
    session.commit()
    session.refresh(world)
    return world_to_response(world)
