"""Add agent_runs.started_at so the trace timeline can show real run order.

Rows recorded before this migration keep a NULL started_at; the trace endpoint
sorts those last.

Revision ID: 0003
Revises: 0002
Create Date: 2026-11-30

"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "agent_runs",
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index(
        "ix_agent_runs_case_started", "agent_runs", ["case_id", "started_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_agent_runs_case_started", table_name="agent_runs")
    op.drop_column("agent_runs", "started_at")
