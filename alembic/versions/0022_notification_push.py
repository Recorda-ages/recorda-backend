"""notification push: when each notification's push went out

Revision ID: 0022_notification_push
Revises: 0021_profile_cover
Create Date: 2026-12-05

Coluna nova `pushed_at`. As notificações que já existem ficam marcadas como enviadas,
para ninguém receber de uma vez o histórico quando o push for ligado.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0022_notification_push"
down_revision: str | None = "0021_profile_cover"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("notification") as batch:
        batch.add_column(
            sa.Column("pushed_at", sa.DateTime(timezone=True), nullable=True)
        )
    op.execute("UPDATE notification SET pushed_at = created_at WHERE pushed_at IS NULL")
    op.create_index(
        "ix_notification_unpushed",
        "notification",
        ["created_at"],
        postgresql_where=sa.text("pushed_at IS NULL"),
        sqlite_where=sa.text("pushed_at IS NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_notification_unpushed", table_name="notification")
    with op.batch_alter_table("notification") as batch:
        batch.drop_column("pushed_at")
