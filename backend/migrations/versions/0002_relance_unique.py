"""Une run terminée ne peut être relancée qu'une fois

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-12 20:14:51.417789
"""

from collections.abc import Sequence

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_unique_constraint(op.f("uq_runs_previous_run_id"), "runs", ["previous_run_id"])


def downgrade() -> None:
    op.drop_constraint(op.f("uq_runs_previous_run_id"), "runs", type_="unique")
