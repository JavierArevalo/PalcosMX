"""Add owner_profiles and backfill owners/preferences for the single-account model

Revision ID: a7f3c2d91e40
Revises: c241d612a770
Create Date: 2026-11-06 10:00:00.000000

Owning suites becomes a capability on a regular account (an OwnerProfile)
instead of a separate `owner` account type. Data moves:

- every user whose legacy `role` is 'owner' gets a `verified` profile
  (they're demo accounts; see docs/tasks/single-account.md, decision 3)
- `preferences` is filled with the defaults wherever it is NULL, because
  every account can now rent and the renter UI expects it

The `role` column is intentionally left in place (decision 2) so the
previous deployment keeps working after a rollback.
"""
import datetime
import uuid
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'a7f3c2d91e40'
down_revision: Union[str, Sequence[str], None] = 'c241d612a770'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Mirrors models.DEFAULT_PREFERENCES at the time of this migration. Kept
# inline on purpose: a migration must not drift with the model later.
DEFAULT_PREFERENCES = {
    "price_min": None,
    "price_max": None,
    "preferred_stadiums": [],
    "preferred_teams": [],
    "capacity_bucket": None,
}


def _now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).isoformat()


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        'owner_profiles',
        sa.Column('id', sa.String(length=12), nullable=False),
        sa.Column('user_id', sa.String(length=12), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('verification_notes', sa.Text(), nullable=True),
        sa.Column('created_at', sa.String(), nullable=False),
        sa.Column('updated_at', sa.String(), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name='fk_owner_profiles_user_id_users'),
        sa.PrimaryKeyConstraint('id'),
        sa.UniqueConstraint('user_id', name='uq_owner_profiles_user_id'),
    )

    conn = op.get_bind()
    users = sa.table(
        'users',
        sa.column('id', sa.String),
        sa.column('role', sa.String),
        sa.column('preferences', sa.JSON),
    )
    profiles = sa.table(
        'owner_profiles',
        sa.column('id', sa.String),
        sa.column('user_id', sa.String),
        sa.column('status', sa.String),
        sa.column('verification_notes', sa.Text),
        sa.column('created_at', sa.String),
        sa.column('updated_at', sa.String),
    )

    now = _now()
    owner_ids = conn.execute(
        sa.select(users.c.id).where(users.c.role == 'owner')
    ).scalars().all()
    if owner_ids:
        conn.execute(profiles.insert(), [
            {
                'id': uuid.uuid4().hex[:12],
                'user_id': uid,
                'status': 'verified',
                'verification_notes': 'Verificado automáticamente en la migración al modelo de cuenta única.',
                'created_at': now,
                'updated_at': now,
            }
            for uid in owner_ids
        ])

    # JSON NULL vs SQL NULL differ per backend, so compare in Python.
    rows = conn.execute(sa.select(users.c.id, users.c.preferences)).all()
    for uid, prefs in rows:
        if prefs is None:
            conn.execute(
                users.update().where(users.c.id == uid)
                .values(preferences=dict(DEFAULT_PREFERENCES))
            )


def downgrade() -> None:
    """Downgrade schema.

    Dropping the table is enough: the `role` column still says 'owner' for
    every pre-migration owner, so the previous code finds them again.
    Accounts that became owners *after* this migration lose that
    capability on downgrade (they keep role='renter'), and the
    backfilled preferences are left in place because they're harmless to
    the old code (it simply ignores them for owners).
    """
    op.drop_table('owner_profiles')
