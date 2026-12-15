"""Rôles de la plateforme alignés sur le cahier des charges (WEB-01) : Administrateur et Collaborateur.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-15 13:00:00+00:00
"""

from collections.abc import Sequence

from alembic import op


revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

RENAMES = (("Super-administrateur", "Administrateur"), ("Analyste", "Collaborateur"))


def upgrade() -> None:
    for old, new in RENAMES:
        op.execute(f"UPDATE roles SET name = '{new}' WHERE name = '{old}'")  # noqa: S608 (constantes)


def downgrade() -> None:
    for old, new in RENAMES:
        op.execute(f"UPDATE roles SET name = '{old}' WHERE name = '{new}'")  # noqa: S608 (constantes)
