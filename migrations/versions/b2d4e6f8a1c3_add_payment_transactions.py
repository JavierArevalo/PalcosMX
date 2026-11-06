"""add payment transactions

Revision ID: b2d4e6f8a1c3
Revises: 3439e4312b12
Create Date: 2026-11-06 16:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "b2d4e6f8a1c3"
down_revision: Union[str, Sequence[str], None] = "3439e4312b12"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "payment_transactions",
        sa.Column("id", sa.String(length=12), nullable=False),
        sa.Column("rent_request_id", sa.String(length=12), nullable=False),
        sa.Column("renter_id", sa.String(length=12), nullable=False),
        sa.Column("box_id", sa.String(length=12), nullable=False),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("status", sa.String(length=40), nullable=False),
        sa.Column("amount", sa.Numeric(precision=12, scale=2), nullable=False),
        sa.Column("currency", sa.String(length=3), nullable=False),
        sa.Column("provider", sa.String(length=20), nullable=False),
        sa.Column("provider_id", sa.String(), nullable=True),
        sa.Column("note", sa.Text(), nullable=False),
        sa.Column("created_at", sa.String(), nullable=False),
        sa.ForeignKeyConstraint(["box_id"], ["boxes.id"]),
        sa.ForeignKeyConstraint(["rent_request_id"], ["rent_requests.id"]),
        sa.ForeignKeyConstraint(["renter_id"], ["users.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("kind", "provider_id", name="uq_payment_kind_provider_id"),
    )
    op.create_index("ix_payment_transactions_rent_request_id", "payment_transactions", ["rent_request_id"])
    op.create_index("ix_payment_transactions_renter_id", "payment_transactions", ["renter_id"])
    op.create_index("ix_payment_transactions_box_id", "payment_transactions", ["box_id"])
    op.create_index("ix_payment_transactions_provider_id", "payment_transactions", ["provider_id"])


def downgrade() -> None:
    op.drop_table("payment_transactions")
