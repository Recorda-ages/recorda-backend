"""trend response show_names: whether the card shows each item's name

Revision ID: 0023_trend_show_names
Revises: 0022_notification_push
Create Date: 2026-12-16

Coluna nova `show_names`, só aditiva. As respostas que já existem ficam com os nomes
(`true`), que é como os layouts Destaque e Lista sempre apareceram.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0023_trend_show_names"
down_revision: str | None = "0022_notification_push"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("trend_response") as batch:
        batch.add_column(
            sa.Column(
                "show_names", sa.Boolean(), nullable=False, server_default=sa.true()
            )
        )


def downgrade() -> None:
    with op.batch_alter_table("trend_response") as batch:
        batch.drop_column("show_names")
