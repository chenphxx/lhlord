"""Add world tiers and scope catalog data by world.

Revision ID: 20261201_0007
Revises: 20261201_0006
Create Date: 2026-12-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261201_0007"
down_revision: Union[str, None] = "20261201_0006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DEFAULT_SMALL_WORLD_ID = "00000000-0000-4000-8000-000000000001"


def upgrade() -> None:
    """
    @brief Add world records and assign existing catalog data to a small world

    @return None
    """

    worlds = op.create_table(
        "worlds",
        sa.Column(
            "id",
            sa.Uuid(),
            nullable=False
        ),
        sa.Column(
            "tier",
            sa.String(length=16),
            nullable=False
        ),
        sa.Column(
            "name",
            sa.String(length=80),
            nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False
        ),
        sa.CheckConstraint(
            "tier IN ('small', 'large', 'immortal', 'upper')",
            name="ck_worlds_tier"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint(
            "tier",
            "name",
            name="uq_worlds_tier_name"
        )
    )
    op.create_index(
        "ix_worlds_tier_created_at",
        "worlds",
        [
            "tier",
            "created_at"
        ],
        unique=False
    )
    op.bulk_insert(
        worlds,
        [
            {
                "id": DEFAULT_SMALL_WORLD_ID,
                "tier": "small",
                "name": "青岚小世界"
            },
            {
                "id": "00000000-0000-4000-8000-000000000002",
                "tier": "large",
                "name": "玄天大世界"
            },
            {
                "id": "00000000-0000-4000-8000-000000000003",
                "tier": "immortal",
                "name": "太清仙界"
            },
            {
                "id": "00000000-0000-4000-8000-000000000004",
                "tier": "upper",
                "name": "鸿蒙上界"
            }
        ]
    )

    for table_name in (
        "cards",
        "custom_field_definitions",
        "custom_relation_definitions"
    ):
        op.add_column(
            table_name,
            sa.Column(
                "world_id",
                sa.Uuid(),
                nullable=True
            )
        )
        op.execute(
            sa.text(
                f"UPDATE {table_name} "
                f"SET world_id = '{DEFAULT_SMALL_WORLD_ID}'"
            )
        )
        op.alter_column(
            table_name,
            "world_id",
            existing_type=sa.Uuid(),
            nullable=False
        )
        op.create_foreign_key(
            f"fk_{table_name}_world_id_worlds",
            table_name,
            "worlds",
            ["world_id"],
            ["id"],
            ondelete="CASCADE"
        )

    op.drop_index(
        "ix_cards_card_type_created_at",
        table_name="cards"
    )
    op.create_index(
        "ix_cards_world_type_created_at",
        "cards",
        [
            "world_id",
            "card_type",
            "created_at"
        ],
        unique=False
    )

    op.drop_index(
        "ix_custom_field_definitions_type_position",
        table_name="custom_field_definitions"
    )
    op.drop_constraint(
        "uq_custom_field_definitions_type_key",
        "custom_field_definitions",
        type_="unique"
    )
    op.create_unique_constraint(
        "uq_custom_field_definitions_world_type_key",
        "custom_field_definitions",
        [
            "world_id",
            "card_type",
            "field_key"
        ]
    )
    op.create_index(
        "ix_custom_field_definitions_world_type_position",
        "custom_field_definitions",
        [
            "world_id",
            "card_type",
            "position"
        ],
        unique=False
    )

    op.drop_index(
        "ix_custom_relation_definitions_type_position",
        table_name="custom_relation_definitions"
    )
    op.drop_constraint(
        "uq_custom_relation_definitions_type_labels",
        "custom_relation_definitions",
        type_="unique"
    )
    op.create_unique_constraint(
        "uq_custom_relation_definitions_world_type_labels",
        "custom_relation_definitions",
        [
            "world_id",
            "card_type",
            "forward_label",
            "inverse_label"
        ]
    )
    op.create_index(
        "ix_custom_relation_definitions_world_type_position",
        "custom_relation_definitions",
        [
            "world_id",
            "card_type",
            "position"
        ],
        unique=False
    )


def downgrade() -> None:
    """
    @brief Remove world scoping from catalog data

    @return None
    """

    op.drop_index(
        "ix_custom_relation_definitions_world_type_position",
        table_name="custom_relation_definitions"
    )
    op.drop_constraint(
        "uq_custom_relation_definitions_world_type_labels",
        "custom_relation_definitions",
        type_="unique"
    )
    op.create_unique_constraint(
        "uq_custom_relation_definitions_type_labels",
        "custom_relation_definitions",
        [
            "card_type",
            "forward_label",
            "inverse_label"
        ]
    )
    op.create_index(
        "ix_custom_relation_definitions_type_position",
        "custom_relation_definitions",
        [
            "card_type",
            "position"
        ],
        unique=False
    )

    op.drop_index(
        "ix_custom_field_definitions_world_type_position",
        table_name="custom_field_definitions"
    )
    op.drop_constraint(
        "uq_custom_field_definitions_world_type_key",
        "custom_field_definitions",
        type_="unique"
    )
    op.create_unique_constraint(
        "uq_custom_field_definitions_type_key",
        "custom_field_definitions",
        [
            "card_type",
            "field_key"
        ]
    )
    op.create_index(
        "ix_custom_field_definitions_type_position",
        "custom_field_definitions",
        [
            "card_type",
            "position"
        ],
        unique=False
    )

    op.drop_index(
        "ix_cards_world_type_created_at",
        table_name="cards"
    )
    op.create_index(
        "ix_cards_card_type_created_at",
        "cards",
        [
            "card_type",
            "created_at"
        ],
        unique=False
    )

    for table_name in (
        "custom_relation_definitions",
        "custom_field_definitions",
        "cards"
    ):
        op.drop_constraint(
            f"fk_{table_name}_world_id_worlds",
            table_name,
            type_="foreignkey"
        )
        op.drop_column(table_name, "world_id")

    op.drop_index(
        "ix_worlds_tier_created_at",
        table_name="worlds"
    )
    op.drop_table("worlds")
