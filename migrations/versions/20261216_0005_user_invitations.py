"""back-office accounts without password and user invitations

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-16 09:00:00.000000+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0005'
down_revision: str | None = '0004'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table('users') as batch:
        batch.alter_column('hashed_password', existing_type=sa.String(length=255), nullable=True)
    op.create_table(
        'user_invitations',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('token_hash', sa.String(length=64), nullable=False),
        sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], name=op.f('fk_user_invitations_user_id_users'), ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id', name=op.f('pk_user_invitations')),
        sa.UniqueConstraint('token_hash', name=op.f('uq_user_invitations_token_hash')),
    )
    op.create_index(op.f('ix_user_invitations_user_id'), 'user_invitations', ['user_id'], unique=False)


def downgrade() -> None:
    op.drop_index(op.f('ix_user_invitations_user_id'), table_name='user_invitations')
    op.drop_table('user_invitations')
    op.execute("DELETE FROM users WHERE hashed_password IS NULL")
    with op.batch_alter_table('users') as batch:
        batch.alter_column('hashed_password', existing_type=sa.String(length=255), nullable=False)
