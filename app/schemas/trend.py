"""Contratos das Trends, das respostas e do Feed com os dois tipos de post."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.feed import FeedAuthor, FeedItem

ItemType = Literal["ALBUM", "ARTIST", "TRACK"]
TrendItemType = Literal["ALBUM", "ARTIST", "TRACK", "MIXED"]
Theme = Literal["COVER", "PAPER", "DARK"]
Layout = Literal["HERO", "LIST", "GRID"]


class TrendRead(BaseModel):
    trend_id: UUID
    title: str
    prompt: str
    item_type: TrendItemType
    item_count: int
    scope_deezer_artist_id: str | None = None
    scope_artist_name: str | None = None
    # Semana (segunda-feira) em que a Trend foi publicada pela primeira vez.
    week_start: date | None = None


class TrendResponseItemCreate(BaseModel):
    item_type: ItemType
    deezer_id: str = Field(pattern=r"^\d{1,20}$")


class TrendResponseCreate(BaseModel):
    items: list[TrendResponseItemCreate] = Field(min_length=1, max_length=6)
    theme: Theme
    layout: Layout
    # Nomes dos itens no card; quem não manda (app antigo) fica com os nomes.
    show_names: bool = True
    via_response_id: UUID | None = None


class TrendResponseItemRead(BaseModel):
    position: int
    item_type: ItemType
    deezer_id: str
    title: str
    subtitle: str | None = None
    image_url: str


class TrendResponseVia(BaseModel):
    response_id: UUID
    username: str


class TrendResponseRead(BaseModel):
    response_id: UUID
    trend: TrendRead
    author: FeedAuthor
    theme: Theme
    layout: Layout
    show_names: bool = True
    items: list[TrendResponseItemRead]
    via: TrendResponseVia | None = None
    likes_count: int
    is_liked: bool
    comments_count: int
    created_at: datetime


class TrendResponsePage(BaseModel):
    items: list[TrendResponseRead]
    next_cursor: str | None = None


class TrendDetail(TrendRead):
    responses_count: int
    my_response_id: UUID | None = None
    following_responses: list[TrendResponseRead]


class CurrentTrend(TrendDetail):
    """Trend da semana, a mesma para todos, inclusive no primeiro acesso."""

    next_trend_at: datetime


class TrendHistoryItem(TrendRead):
    """Uma Trend já publicada, na lista de todas as Trends."""

    # Semana mais recente em que a Trend rodou (a fila reaproveita as antigas).
    last_week_start: date
    is_current: bool
    responses_count: int
    my_response_id: UUID | None = None
    # Capas do primeiro item das respostas mais recentes, para a vitrine.
    preview_images: list[str]


class TrendHistory(BaseModel):
    items: list[TrendHistoryItem]


class TimelineItem(BaseModel):
    kind: Literal["RECORDA", "TREND_RESPONSE"]
    recorda: FeedItem | None = None
    trend_response: TrendResponseRead | None = None


class TimelinePage(BaseModel):
    items: list[TimelineItem]
    next_cursor: str | None = None
