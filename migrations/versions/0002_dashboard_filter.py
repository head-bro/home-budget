"""Domyślny filtr instrumentów w podsumowaniu

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.add_column(sa.Column("dashboard_excluded", sa.Text(), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("users") as batch:
        batch.drop_column("dashboard_excluded")
