"""Add the environment-synchronized administrator account.

Revision ID: 20261201_0006
Revises: 20261127_0005
Create Date: 2026-12-01
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261201_0006"
down_revision: Union[str, None] = "20261127_0005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """
    @brief Create the single administrator account table

    @return None
    """

    op.create_table(
        "admin_accounts",
        sa.Column(
            "id",
            sa.Integer(),
            nullable=False
        ),
        sa.Column(
            "username",
            sa.String(length=64),
            nullable=False
        ),
        sa.Column(
            "password_hash",
            sa.String(length=256),
            nullable=False
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False
        ),
        sa.CheckConstraint(
            "id = 1",
            name="ck_admin_accounts_single_row"
        ),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username")
    )


def downgrade() -> None:
    """
    @brief Remove the administrator account table

    @return None
    """

    op.drop_table("admin_accounts")
