"""Pauses des joueurs : périodes pendant lesquelles leurs parties ne comptent pas

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-14 20:15:43.049317
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "member_pauses",
        sa.Column("id", sa.Integer(), sa.Identity(always=False), nullable=False),
        sa.Column("run_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(
            ["run_id"], ["runs.id"], name=op.f("fk_member_pauses_run_id_runs"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["user_id"],
            ["users.id"],
            name=op.f("fk_member_pauses_user_id_users"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_member_pauses")),
    )
    op.create_index("ix_member_pauses_member", "member_pauses", ["run_id", "user_id"], unique=False)
    op.create_index(
        "uq_member_pauses_open",
        "member_pauses",
        ["run_id", "user_id"],
        unique=True,
        postgresql_where=sa.text("ended_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index(
        "uq_member_pauses_open",
        table_name="member_pauses",
        postgresql_where=sa.text("ended_at IS NULL"),
    )
    op.drop_index("ix_member_pauses_member", table_name="member_pauses")
    op.drop_table("member_pauses")
