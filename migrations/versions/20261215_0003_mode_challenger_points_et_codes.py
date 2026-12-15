"""Mode Challenger : compte par téléphone ou e-mail, codes de confirmation, journal des points, rattachement.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-15 12:10:32.575979+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0003'
down_revision: str | None = '0002'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('verification_codes',
    sa.Column('id', sa.String(length=36), nullable=False),
    sa.Column('contributor_id', sa.String(length=36), nullable=False),
    sa.Column('channel', sa.String(length=8), nullable=False),
    sa.Column('destination', sa.String(length=255), nullable=False),
    sa.Column('code_hash', sa.String(length=64), nullable=False),
    sa.Column('attempts', sa.Integer(), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('consumed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['contributor_id'], ['contributors.id'], name=op.f('fk_verification_codes_contributor_id_contributors'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_verification_codes'))
    )
    op.create_index(op.f('ix_verification_codes_contributor_id'), 'verification_codes', ['contributor_id'], unique=False)
    op.create_index(op.f('ix_verification_codes_created_at'), 'verification_codes', ['created_at'], unique=False)
    op.create_index(op.f('ix_verification_codes_destination'), 'verification_codes', ['destination'], unique=False)
    op.create_table('reward_events',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('contributor_id', sa.String(length=36), nullable=False),
    sa.Column('recording_id', sa.String(length=36), nullable=False),
    sa.Column('kind', sa.String(length=16), nullable=False),
    sa.Column('points', sa.Integer(), nullable=False),
    sa.Column('status', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['contributor_id'], ['contributors.id'], name=op.f('fk_reward_events_contributor_id_contributors'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['recording_id'], ['recordings.id'], name=op.f('fk_reward_events_recording_id_recordings'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_reward_events')),
    sa.UniqueConstraint('kind', 'recording_id', 'contributor_id', name='one_per_kind')
    )
    op.create_index(op.f('ix_reward_events_contributor_id'), 'reward_events', ['contributor_id'], unique=False)
    op.create_index(op.f('ix_reward_events_recording_id'), 'reward_events', ['recording_id'], unique=False)
    op.create_index(op.f('ix_reward_events_status'), 'reward_events', ['status'], unique=False)
    op.add_column('contributors', sa.Column('mode', sa.String(length=16), server_default='simple', nullable=False))
    op.add_column('contributors', sa.Column('phone', sa.String(length=20), nullable=True))
    op.add_column('contributors', sa.Column('email', sa.String(length=255), nullable=True))
    op.add_column('contributors', sa.Column('account_verified_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('contributors', sa.Column('merged_into_id', sa.String(length=36), nullable=True))
    op.create_index(op.f('ix_contributors_merged_into_id'), 'contributors', ['merged_into_id'], unique=False)
    op.create_index(op.f('ix_contributors_mode'), 'contributors', ['mode'], unique=False)
    op.create_unique_constraint(op.f('uq_contributors_email'), 'contributors', ['email'])
    op.create_unique_constraint(op.f('uq_contributors_phone'), 'contributors', ['phone'])
    op.create_foreign_key(op.f('fk_contributors_merged_into_id_contributors'), 'contributors', 'contributors', ['merged_into_id'], ['id'], ondelete='SET NULL')


def downgrade() -> None:
    op.drop_constraint(op.f('fk_contributors_merged_into_id_contributors'), 'contributors', type_='foreignkey')
    op.drop_constraint(op.f('uq_contributors_phone'), 'contributors', type_='unique')
    op.drop_constraint(op.f('uq_contributors_email'), 'contributors', type_='unique')
    op.drop_index(op.f('ix_contributors_mode'), table_name='contributors')
    op.drop_index(op.f('ix_contributors_merged_into_id'), table_name='contributors')
    op.drop_column('contributors', 'merged_into_id')
    op.drop_column('contributors', 'account_verified_at')
    op.drop_column('contributors', 'email')
    op.drop_column('contributors', 'phone')
    op.drop_column('contributors', 'mode')
    op.drop_index(op.f('ix_reward_events_status'), table_name='reward_events')
    op.drop_index(op.f('ix_reward_events_recording_id'), table_name='reward_events')
    op.drop_index(op.f('ix_reward_events_contributor_id'), table_name='reward_events')
    op.drop_table('reward_events')
    op.drop_index(op.f('ix_verification_codes_destination'), table_name='verification_codes')
    op.drop_index(op.f('ix_verification_codes_created_at'), table_name='verification_codes')
    op.drop_index(op.f('ix_verification_codes_contributor_id'), table_name='verification_codes')
    op.drop_table('verification_codes')
