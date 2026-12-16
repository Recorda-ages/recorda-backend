"""Adivinha o som: a música do dia e a partida de cada pessoa.

A música do dia guarda uma cópia dos dados do Deezer e os primeiros segundos da
prévia em MP3, para que as partidas nunca dependam do Deezer para o áudio.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import now_utc
from app.db.session import Base

STATUS_PLAYING = "playing"
STATUS_WON = "won"
STATUS_LOST = "lost"
PLAY_STATUSES = (STATUS_PLAYING, STATUS_WON, STATUS_LOST)

RESULT_WRONG = "wrong"
RESULT_SKIP = "skip"
RESULT_ARTIST = "artist"
RESULT_CORRECT = "correct"


class DailySongGame(Base):
    __tablename__ = "daily_song_games"
    __table_args__ = (
        UniqueConstraint("game_date", name="uq_daily_song_games_game_date"),
        Index("ix_daily_song_games_deezer_track_id", "deezer_track_id"),
    )

    game_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4
    )
    game_date: Mapped[date] = mapped_column(Date, nullable=False)
    game_number: Mapped[int] = mapped_column(Integer, nullable=False)
    deezer_track_id: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    artist_name: Mapped[str] = mapped_column(String, nullable=False)
    deezer_artist_id: Mapped[str | None] = mapped_column(String, nullable=True)
    album_title: Mapped[str | None] = mapped_column(String, nullable=True)
    cover_url: Mapped[str | None] = mapped_column(String, nullable=True)
    # Primeiros 16 s da prévia, cortados em quadros MP3 inteiros.
    audio_clip: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )


class DailySongPlay(Base):
    __tablename__ = "daily_song_plays"
    __table_args__ = (
        UniqueConstraint("game_id", "user_id", name="uq_daily_song_plays_game_user"),
        CheckConstraint(
            "status IN ('playing', 'won', 'lost')", name="ck_daily_song_plays_status"
        ),
        Index("ix_daily_song_plays_user_id", "user_id"),
    )

    play_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4
    )
    game_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("daily_song_games.game_id", ondelete="CASCADE"),
        nullable=False,
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("app_user.user_id", ondelete="CASCADE"), nullable=False
    )
    status: Mapped[str] = mapped_column(String, nullable=False)
    attempts_used: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # Lista de {result, deezer_track_id, title, artist}, na ordem dos palpites.
    guesses: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
