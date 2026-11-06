"""Add auth throttles and confirmation codes

Revision ID: 7f3a9c21d4e8
Revises: c241d612a770
Create Date: 2026-11-06 12:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "7f3a9c21d4e8"
down_revision: Union[str, Sequence[str], None] = "c241d612a770"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "auth_throttles",
        sa.Column("key", sa.String(length=64), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.Column("reset_at", sa.Float(), nullable=False),
        sa.PrimaryKeyConstraint("key"),
    )
    op.create_index(op.f("ix_auth_throttles_reset_at"), "auth_throttles", ["reset_at"])
    op.create_table(
        "confirmation_codes",
        sa.Column("user_id", sa.String(length=12), nullable=False),
        sa.Column("code_hash", sa.String(length=64), nullable=False),
        sa.Column("expires_at", sa.Float(), nullable=False),
        sa.ForeignKeyConstraint(["user_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id"),
    )


def downgrade() -> None:
    op.drop_table("confirmation_codes")
    op.drop_index(op.f("ix_auth_throttles_reset_at"), table_name="auth_throttles")
    op.drop_table("auth_throttles")
