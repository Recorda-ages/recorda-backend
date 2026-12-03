"""likes, comments and notifications for trend responses

Revision ID: 0016_trend_social
Revises: 0015_trend_seed
Create Date: 2026-12-02

Em `notification`: coluna nova e nula (não reescreve a tabela) e a check de
tipos recriada com os três tipos de Trend.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016_trend_social"
down_revision: str | None = "0015_trend_seed"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FK_NAME = "fk_notification_trend_response_id"
PREVIOUS_TYPES = (
    "'FOLLOW_REQUEST', 'FOLLOW_ACCEPTED', 'NEW_FOLLOWER', 'LIKE', 'COMMENT', "
    "'MENTION', 'CONTENT_REMOVED'"
)
TREND_TYPES = "'TREND_RESPONSE', 'TREND_LIKE', 'TREND_COMMENT'"


def upgrade() -> None:
    op.create_table(
        "trend_response_like",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("response_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.user_id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["response_id"], ["trend_response.response_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("user_id", "response_id"),
    )
    op.create_index(
        "ix_trend_response_like_response_id", "trend_response_like", ["response_id"]
    )

    op.create_table(
        "trend_response_comment",
        sa.Column(
            "comment_id",
            sa.Uuid(),
            nullable=False,
            server_default=sa.text("gen_random_uuid()"),
        ),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("response_id", sa.Uuid(), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.user_id"]),
        sa.ForeignKeyConstraint(
            ["response_id"], ["trend_response.response_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("comment_id"),
    )
    op.create_index(
        "ix_trend_response_comment_response_id",
        "trend_response_comment",
        ["response_id"],
    )

    op.add_column(
        "notification", sa.Column("trend_response_id", sa.Uuid(), nullable=True)
    )
    op.create_foreign_key(
        FK_NAME,
        "notification",
        "trend_response",
        ["trend_response_id"],
        ["response_id"],
        ondelete="SET NULL",
    )
    op.drop_constraint("ck_notification_type", "notification", type_="check")
    op.create_check_constraint(
        "ck_notification_type",
        "notification",
        f"type IN ({PREVIOUS_TYPES}, {TREND_TYPES})",
    )


def downgrade() -> None:
    # Os tipos novos deixam de existir na versão anterior do contrato.
    op.execute(f"DELETE FROM notification WHERE type IN ({TREND_TYPES})")
    op.drop_constraint("ck_notification_type", "notification", type_="check")
    op.create_check_constraint(
        "ck_notification_type", "notification", f"type IN ({PREVIOUS_TYPES})"
    )
    op.drop_constraint(FK_NAME, "notification", type_="foreignkey")
    op.drop_column("notification", "trend_response_id")
    op.drop_table("trend_response_comment")
    op.drop_table("trend_response_like")
