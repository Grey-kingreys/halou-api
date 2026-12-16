"""accounts carry the profile of the person (name, age range, gender, region)

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-16 10:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0007'
down_revision: str | None = '0006'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('accounts', sa.Column('display_name', sa.String(length=80), nullable=True))
    op.add_column('accounts', sa.Column('age_range', sa.String(length=16), nullable=True))
    op.add_column('accounts', sa.Column('gender', sa.String(length=16), nullable=True))
    op.add_column('accounts', sa.Column('region', sa.String(length=32), nullable=True))


def downgrade() -> None:
    op.drop_column('accounts', 'region')
    op.drop_column('accounts', 'gender')
    op.drop_column('accounts', 'age_range')
    op.drop_column('accounts', 'display_name')
