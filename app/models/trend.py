"""Trends: o desafio, as respostas (posts) e os itens escolhidos em cada uma.

Cada resposta guarda dados, não imagem: o app desenha o card a partir do tema,
do layout e da cópia dos itens do Deezer feita no momento da publicação.
"""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    SmallInteger,
    String,
    Text,
    Uuid,
    func,
    text,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import now_utc
from app.db.session import Base

ITEM_ALBUM = "ALBUM"
ITEM_ARTIST = "ARTIST"
ITEM_TRACK = "TRACK"
ITEM_MIXED = "MIXED"
ITEM_TYPES = (ITEM_ALBUM, ITEM_ARTIST, ITEM_TRACK)
TREND_ITEM_TYPES = (*ITEM_TYPES, ITEM_MIXED)
ITEM_COUNTS = (1, 3, 4, 5, 6)

THEME_COVER = "COVER"
THEME_PAPER = "PAPER"
THEME_DARK = "DARK"
THEMES = (THEME_COVER, THEME_PAPER, THEME_DARK)

LAYOUT_HERO = "HERO"
LAYOUT_LIST = "LIST"
LAYOUT_GRID = "GRID"
LAYOUTS = (LAYOUT_HERO, LAYOUT_LIST, LAYOUT_GRID)

TITLE_MAX_LENGTH = 80
PROMPT_MAX_LENGTH = 160

LIVE = text("deleted_at IS NULL")


def _in_list(values) -> str:
    return ", ".join(
        f"'{value}'" if isinstance(value, str) else str(value) for value in values
    )


class Trend(Base):
    __tablename__ = "trend"
    __table_args__ = (
        CheckConstraint(
            f"item_type IN ({_in_list(TREND_ITEM_TYPES)})", name="ck_trend_item_type"
        ),
        CheckConstraint(
            f"item_count IN ({_in_list(ITEM_COUNTS)})", name="ck_trend_item_count"
        ),
        CheckConstraint(
            f"length(prompt) <= {PROMPT_MAX_LENGTH}", name="ck_trend_prompt_length"
        ),
        Index(
            "ix_trend_live_created_at",
            "created_at",
            postgresql_where=LIVE,
            sqlite_where=LIVE,
        ),
    )

    trend_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4
    )
    title: Mapped[str] = mapped_column(String(TITLE_MAX_LENGTH), nullable=False)
    prompt: Mapped[str] = mapped_column(Text, nullable=False)
    item_type: Mapped[str] = mapped_column(String, nullable=False)
    item_count: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    creator_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("app_user.user_id", ondelete="SET NULL"), nullable=True
    )
    scope_deezer_artist_id: Mapped[str | None] = mapped_column(String, nullable=True)
    scope_artist_name: Mapped[str | None] = mapped_column(String, nullable=True)
    # Trend sazonal (ex.: "Álbuns favoritos de 2026"): só é sorteada até a semana
    # que começa nesta segunda-feira e, enquanto vale, passa na frente da fila.
    # Depois disso não volta nem quando a fila recicla. Nulo: sempre na fila.
    queue_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class TrendResponse(Base):
    __tablename__ = "trend_response"
    __table_args__ = (
        CheckConstraint(
            f"theme IN ({_in_list(THEMES)})", name="ck_trend_response_theme"
        ),
        CheckConstraint(
            f"layout IN ({_in_list(LAYOUTS)})", name="ck_trend_response_layout"
        ),
        Index(
            "uq_trend_response_user_trend_live",
            "user_id",
            "trend_id",
            unique=True,
            postgresql_where=LIVE,
            sqlite_where=LIVE,
        ),
        Index(
            "ix_trend_response_trend_id_created_at", "trend_id", text("created_at DESC")
        ),
        Index(
            "ix_trend_response_user_id_created_at", "user_id", text("created_at DESC")
        ),
    )

    response_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4
    )
    trend_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("trend.trend_id"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("app_user.user_id"), nullable=False
    )
    theme: Mapped[str] = mapped_column(String, nullable=False)
    layout: Mapped[str] = mapped_column(String, nullable=False)
    # Se o card mostra o nome de cada álbum, artista ou música junto da imagem.
    show_names: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default=true()
    )
    via_response_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("trend_response.response_id", ondelete="SET NULL"),
        nullable=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class TrendResponseItem(Base):
    __tablename__ = "trend_response_item"
    __table_args__ = (
        CheckConstraint(
            f"item_type IN ({_in_list(ITEM_TYPES)})",
            name="ck_trend_response_item_type",
        ),
        CheckConstraint(
            "position BETWEEN 1 AND 6", name="ck_trend_response_item_position"
        ),
        Index("ix_trend_response_item_type_deezer_id", "item_type", "deezer_id"),
        Index(
            "uq_trend_response_item_unique_pick",
            "response_id",
            "item_type",
            "deezer_id",
            unique=True,
        ),
    )

    response_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("trend_response.response_id", ondelete="CASCADE"),
        primary_key=True,
    )
    position: Mapped[int] = mapped_column(SmallInteger, primary_key=True)
    item_type: Mapped[str] = mapped_column(String, nullable=False)
    deezer_id: Mapped[str] = mapped_column(String, nullable=False)
    title: Mapped[str] = mapped_column(String, nullable=False)
    subtitle: Mapped[str | None] = mapped_column(String, nullable=True)
    image_url: Mapped[str] = mapped_column(String, nullable=False)


class TrendResponseLike(Base):
    __tablename__ = "trend_response_like"
    __table_args__ = (Index("ix_trend_response_like_response_id", "response_id"),)

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("app_user.user_id", ondelete="CASCADE"), primary_key=True
    )
    response_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("trend_response.response_id", ondelete="CASCADE"),
        primary_key=True,
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )


class TrendResponseComment(Base):
    __tablename__ = "trend_response_comment"
    __table_args__ = (Index("ix_trend_response_comment_response_id", "response_id"),)

    comment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("app_user.user_id"), nullable=False
    )
    response_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("trend_response.response_id", ondelete="CASCADE"),
        nullable=False,
    )
    content: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class TrendWeek(Base):
    """Trend publicada em cada semana (segunda-feira, horário de São Paulo).

    A semana é preenchida na primeira consulta, com a próxima Trend da fila;
    o time pode agendar semanas futuras inserindo linhas aqui.
    """

    __tablename__ = "trend_week"
    __table_args__ = (Index("ix_trend_week_trend_id", "trend_id"),)

    week_start: Mapped[date] = mapped_column(Date, primary_key=True)
    trend_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("trend.trend_id"), nullable=False
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )
