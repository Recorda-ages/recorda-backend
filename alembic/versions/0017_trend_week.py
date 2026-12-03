"""weekly trend schedule

Revision ID: 0017_trend_week
Revises: 0016_trend_social
Create Date: 2026-12-02

Uma Trend por semana para todos. Tabela nova: nenhuma tabela existente muda.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0017_trend_week"
down_revision: str | None = "0016_trend_social"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "trend_week",
        sa.Column("week_start", sa.Date(), nullable=False),
        sa.Column("trend_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["trend_id"], ["trend.trend_id"]),
        sa.PrimaryKeyConstraint("week_start"),
    )
    op.create_index("ix_trend_week_trend_id", "trend_week", ["trend_id"])


def downgrade() -> None:
    op.drop_table("trend_week")
