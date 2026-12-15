"""languages carry the audio of their own name

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-15 17:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0004'
down_revision: str | None = '0003'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('languages', sa.Column('name_audio_url', sa.String(length=500), nullable=True))


def downgrade() -> None:
    op.drop_column('languages', 'name_audio_url')
