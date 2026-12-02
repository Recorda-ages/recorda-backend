"""create trend, trend_response and trend_response_item

Revision ID: 0014_trends
Revises: 0013_notification_moderation
Create Date: 2026-12-02

Só cria tabelas novas: nenhuma tabela existente é alterada.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0014_trends"
down_revision: str | None = "0013_notification_moderation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

LIVE = sa.text("deleted_at IS NULL")


def _uuid_pk(name: str) -> sa.Column:
    return sa.Column(
        name, sa.Uuid(), nullable=False, server_default=sa.text("gen_random_uuid()")
    )


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        nullable=False,
        server_default=sa.func.now(),
    )


def upgrade() -> None:
    op.create_table(
        "trend",
        _uuid_pk("trend_id"),
        sa.Column("title", sa.String(length=80), nullable=False),
        sa.Column("prompt", sa.Text(), nullable=False),
        sa.Column("item_type", sa.String(), nullable=False),
        sa.Column("item_count", sa.SmallInteger(), nullable=False),
        sa.Column("creator_id", sa.Uuid(), nullable=True),
        sa.Column("scope_deezer_artist_id", sa.String(), nullable=True),
        sa.Column("scope_artist_name", sa.String(), nullable=True),
        _created_at(),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "item_type IN ('ALBUM', 'ARTIST', 'TRACK', 'MIXED')",
            name="ck_trend_item_type",
        ),
        sa.CheckConstraint("item_count IN (1, 3, 4, 5, 6)", name="ck_trend_item_count"),
        sa.CheckConstraint("length(prompt) <= 160", name="ck_trend_prompt_length"),
        sa.ForeignKeyConstraint(
            ["creator_id"], ["app_user.user_id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("trend_id"),
    )
    op.create_index(
        "ix_trend_live_created_at", "trend", ["created_at"], postgresql_where=LIVE
    )

    op.create_table(
        "trend_response",
        _uuid_pk("response_id"),
        sa.Column("trend_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("theme", sa.String(), nullable=False),
        sa.Column("layout", sa.String(), nullable=False),
        sa.Column("via_response_id", sa.Uuid(), nullable=True),
        _created_at(),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "theme IN ('COVER', 'PAPER', 'DARK')", name="ck_trend_response_theme"
        ),
        sa.CheckConstraint(
            "layout IN ('HERO', 'LIST', 'GRID')", name="ck_trend_response_layout"
        ),
        sa.ForeignKeyConstraint(["trend_id"], ["trend.trend_id"]),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.user_id"]),
        sa.ForeignKeyConstraint(
            ["via_response_id"],
            ["trend_response.response_id"],
            ondelete="SET NULL",
        ),
        sa.PrimaryKeyConstraint("response_id"),
    )
    op.create_index(
        "uq_trend_response_user_trend_live",
        "trend_response",
        ["user_id", "trend_id"],
        unique=True,
        postgresql_where=LIVE,
    )
    op.create_index(
        "ix_trend_response_trend_id_created_at",
        "trend_response",
        ["trend_id", sa.text("created_at DESC")],
    )
    op.create_index(
        "ix_trend_response_user_id_created_at",
        "trend_response",
        ["user_id", sa.text("created_at DESC")],
    )

    op.create_table(
        "trend_response_item",
        sa.Column("response_id", sa.Uuid(), nullable=False),
        sa.Column("position", sa.SmallInteger(), nullable=False),
        sa.Column("item_type", sa.String(), nullable=False),
        sa.Column("deezer_id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("subtitle", sa.String(), nullable=True),
        sa.Column("image_url", sa.String(), nullable=False),
        sa.CheckConstraint(
            "item_type IN ('ALBUM', 'ARTIST', 'TRACK')",
            name="ck_trend_response_item_type",
        ),
        sa.CheckConstraint(
            "position BETWEEN 1 AND 6", name="ck_trend_response_item_position"
        ),
        sa.ForeignKeyConstraint(
            ["response_id"], ["trend_response.response_id"], ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("response_id", "position"),
    )
    op.create_index(
        "ix_trend_response_item_type_deezer_id",
        "trend_response_item",
        ["item_type", "deezer_id"],
    )
    op.create_index(
        "uq_trend_response_item_unique_pick",
        "trend_response_item",
        ["response_id", "item_type", "deezer_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_table("trend_response_item")
    op.drop_table("trend_response")
    op.drop_table("trend")
