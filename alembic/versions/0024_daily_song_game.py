"""daily song game: the song of the day and each user's play

Revision ID: 0024_daily_song_game
Revises: 0023_trend_show_names
Create Date: 2026-12-16

Só aditiva: duas tabelas novas, nenhuma tabela existente muda. O downgrade apaga
as duas tabelas e, com elas, as partidas do Adivinha o som.
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0024_daily_song_game"
down_revision: str | None = "0023_trend_show_names"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "daily_song_games",
        sa.Column("game_id", sa.Uuid(), nullable=False),
        sa.Column("game_date", sa.Date(), nullable=False),
        sa.Column("game_number", sa.Integer(), nullable=False),
        sa.Column("deezer_track_id", sa.String(), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("artist_name", sa.String(), nullable=False),
        sa.Column("deezer_artist_id", sa.String(), nullable=True),
        sa.Column("album_title", sa.String(), nullable=True),
        sa.Column("cover_url", sa.String(), nullable=True),
        sa.Column("audio_clip", sa.LargeBinary(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.PrimaryKeyConstraint("game_id"),
        sa.UniqueConstraint("game_date", name="uq_daily_song_games_game_date"),
    )
    op.create_index(
        "ix_daily_song_games_deezer_track_id", "daily_song_games", ["deezer_track_id"]
    )

    op.create_table(
        "daily_song_plays",
        sa.Column("play_id", sa.Uuid(), nullable=False),
        sa.Column("game_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("attempts_used", sa.SmallInteger(), nullable=False),
        sa.Column("guesses", sa.JSON(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "status IN ('playing', 'won', 'lost')", name="ck_daily_song_plays_status"
        ),
        sa.ForeignKeyConstraint(
            ["game_id"], ["daily_song_games.game_id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["user_id"], ["app_user.user_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("play_id"),
        sa.UniqueConstraint("game_id", "user_id", name="uq_daily_song_plays_game_user"),
    )
    op.create_index("ix_daily_song_plays_user_id", "daily_song_plays", ["user_id"])


def downgrade() -> None:
    op.drop_index("ix_daily_song_plays_user_id", table_name="daily_song_plays")
    op.drop_table("daily_song_plays")
    op.drop_index("ix_daily_song_games_deezer_track_id", table_name="daily_song_games")
    op.drop_table("daily_song_games")
