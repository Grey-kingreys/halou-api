"""prompts carry a French word and sentence (dataset labels)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15 15:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column('prompts', sa.Column('word_fr', sa.String(length=80), nullable=True))
    op.add_column('prompts', sa.Column('sentence_fr', sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column('prompts', 'sentence_fr')
    op.drop_column('prompts', 'word_fr')
