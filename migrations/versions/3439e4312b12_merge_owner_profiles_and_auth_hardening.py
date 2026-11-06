"""Merge owner profiles and auth hardening

Revision ID: 3439e4312b12
Revises: a7f3c2d91e40, 7f3a9c21d4e8
Create Date: 2026-11-06 14:29:22.221491

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '3439e4312b12'
down_revision: Union[str, Sequence[str], None] = ('a7f3c2d91e40', '7f3a9c21d4e8')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
