"""Recurring item amount changes (amount history with an effective date)

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-19
"""
import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "recurring_amount_changes",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("item_id", sa.Integer(), nullable=False),
        sa.Column("valid_from", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(18, 4), nullable=False),
        sa.Column("note", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint("id", name="pk_recurring_amount_changes"),
        sa.ForeignKeyConstraint(
            ["item_id"], ["recurring_items.id"],
            name="fk_recurring_amount_changes_item_id_recurring_items", ondelete="CASCADE",
        ),
        sa.UniqueConstraint("item_id", "valid_from", name="uq_recurring_amount_changes_item_id"),
    )
    op.create_index("ix_recurring_amount_changes_item_id", "recurring_amount_changes", ["item_id"])


def downgrade() -> None:
    op.drop_index("ix_recurring_amount_changes_item_id", table_name="recurring_amount_changes")
    op.drop_table("recurring_amount_changes")
