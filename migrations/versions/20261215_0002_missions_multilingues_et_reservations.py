"""Missions multilingues (une consigne audio et un compteur par langue), réservations de lots, niveau sonore.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-15 12:04:27.566960+00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op


revision: str = '0002'
down_revision: str | None = '0001'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table('assignments',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('prompt_id', sa.String(length=36), nullable=False),
    sa.Column('language_code', sa.String(length=8), nullable=False),
    sa.Column('contributor_id', sa.String(length=36), nullable=False),
    sa.Column('reserved_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('completed_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('recording_id', sa.String(length=36), nullable=True),
    sa.ForeignKeyConstraint(['contributor_id'], ['contributors.id'], name=op.f('fk_assignments_contributor_id_contributors'), ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['language_code'], ['languages.code'], name=op.f('fk_assignments_language_code_languages')),
    sa.ForeignKeyConstraint(['prompt_id'], ['prompts.id'], name=op.f('fk_assignments_prompt_id_prompts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_assignments')),
    sa.UniqueConstraint('prompt_id', 'language_code', 'contributor_id', name='once_per_contributor')
    )
    with op.batch_alter_table('assignments', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_assignments_contributor_id'), ['contributor_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_assignments_expires_at'), ['expires_at'], unique=False)
        batch_op.create_index(batch_op.f('ix_assignments_language_code'), ['language_code'], unique=False)
        batch_op.create_index(batch_op.f('ix_assignments_prompt_id'), ['prompt_id'], unique=False)

    op.create_table('prompt_audios',
    sa.Column('id', sa.Integer(), autoincrement=True, nullable=False),
    sa.Column('prompt_id', sa.String(length=36), nullable=False),
    sa.Column('language_code', sa.String(length=8), nullable=False),
    sa.Column('audio_url', sa.String(length=500), nullable=False),
    sa.Column('text_native', sa.Text(), nullable=True),
    sa.Column('recordings_count', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), server_default=sa.text('CURRENT_TIMESTAMP'), nullable=False),
    sa.ForeignKeyConstraint(['language_code'], ['languages.code'], name=op.f('fk_prompt_audios_language_code_languages')),
    sa.ForeignKeyConstraint(['prompt_id'], ['prompts.id'], name=op.f('fk_prompt_audios_prompt_id_prompts'), ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id', name=op.f('pk_prompt_audios')),
    sa.UniqueConstraint('prompt_id', 'language_code', name='prompt_language')
    )
    with op.batch_alter_table('prompt_audios', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_prompt_audios_language_code'), ['language_code'], unique=False)
        batch_op.create_index(batch_op.f('ix_prompt_audios_prompt_id'), ['prompt_id'], unique=False)

    # Données existantes : chaque consigne monolingue devient une mission avec sa consigne dans sa langue
    with op.batch_alter_table('prompts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('quota', sa.Integer(), server_default='5', nullable=False))
    op.execute('UPDATE prompts SET quota = target_recordings')
    op.execute(
        'INSERT INTO prompt_audios (prompt_id, language_code, audio_url, text_native, recordings_count, created_at, updated_at) '
        'SELECT id, language_code, audio_url, text_native, recordings_count, created_at, updated_at '
        'FROM prompts WHERE audio_url IS NOT NULL'
    )

    with op.batch_alter_table('prompts', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_prompts_language_code'))
        batch_op.drop_constraint(batch_op.f('fk_prompts_language_code_languages'), type_='foreignkey')
        batch_op.drop_column('audio_url')
        batch_op.drop_column('language_code')
        batch_op.drop_column('recordings_count')
        batch_op.drop_column('target_recordings')
        batch_op.drop_column('text_native')

    with op.batch_alter_table('recordings', schema=None) as batch_op:
        batch_op.add_column(sa.Column('level_dbfs', sa.Float(), nullable=True))
        batch_op.add_column(sa.Column('attempts', sa.Integer(), server_default='1', nullable=False))



def downgrade() -> None:
    with op.batch_alter_table('recordings', schema=None) as batch_op:
        batch_op.drop_column('attempts')
        batch_op.drop_column('level_dbfs')

    # Retour arrière avec perte : une mission ne garde que sa première langue
    with op.batch_alter_table('prompts', schema=None) as batch_op:
        batch_op.add_column(sa.Column('text_native', sa.TEXT(), nullable=True))
        batch_op.add_column(sa.Column('target_recordings', sa.INTEGER(), server_default='50', nullable=False))
        batch_op.add_column(sa.Column('recordings_count', sa.INTEGER(), server_default='0', nullable=False))
        batch_op.add_column(sa.Column('language_code', sa.VARCHAR(length=8), nullable=True))
        batch_op.add_column(sa.Column('audio_url', sa.VARCHAR(length=500), nullable=True))
    op.execute(
        'UPDATE prompts SET target_recordings = quota, '
        'language_code = (SELECT MIN(language_code) FROM prompt_audios a WHERE a.prompt_id = prompts.id)'
    )
    op.execute(
        'UPDATE prompts SET '
        'audio_url = (SELECT audio_url FROM prompt_audios a WHERE a.prompt_id = prompts.id AND a.language_code = prompts.language_code), '
        'text_native = (SELECT text_native FROM prompt_audios a WHERE a.prompt_id = prompts.id AND a.language_code = prompts.language_code), '
        'recordings_count = COALESCE((SELECT recordings_count FROM prompt_audios a WHERE a.prompt_id = prompts.id AND a.language_code = prompts.language_code), 0)'
    )
    op.execute("UPDATE prompts SET language_code = (SELECT MIN(code) FROM languages) WHERE language_code IS NULL")
    with op.batch_alter_table('prompts', schema=None) as batch_op:
        batch_op.alter_column('language_code', nullable=False)
        batch_op.create_foreign_key(batch_op.f('fk_prompts_language_code_languages'), 'languages', ['language_code'], ['code'])
        batch_op.create_index(batch_op.f('ix_prompts_language_code'), ['language_code'], unique=False)
        batch_op.drop_column('quota')

    with op.batch_alter_table('prompt_audios', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_prompt_audios_prompt_id'))
        batch_op.drop_index(batch_op.f('ix_prompt_audios_language_code'))

    op.drop_table('prompt_audios')
    with op.batch_alter_table('assignments', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_assignments_prompt_id'))
        batch_op.drop_index(batch_op.f('ix_assignments_language_code'))
        batch_op.drop_index(batch_op.f('ix_assignments_expires_at'))
        batch_op.drop_index(batch_op.f('ix_assignments_contributor_id'))

    op.drop_table('assignments')
