from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.core.music_preview import public_preview_url
from app.schemas.recorda_theme import RecordaThemeRead

MediaType = Literal["PHOTO", "VIDEO"]


class RecordaCreate(BaseModel):
    media_url: str = Field(..., min_length=1)
    media_type: MediaType
    description: str | None = Field(None, max_length=2200)
    deezer_track_id: str = Field(..., min_length=1)
    song_title: str = Field(..., min_length=1)
    song_artist_name: str = Field(..., min_length=1)
    song_cover_url: str = ""
    song_preview_url: str | None = None
    song_genre_name: str | None = None
    mentioned_user_ids: list[UUID] = Field(default_factory=list, max_length=20)
    # Tema do dia; o app envia nulo quando o usuário desmarca.
    theme_id: UUID | None = None


class RecordaUpdate(BaseModel):
    description: str | None = Field(None, max_length=2200)


class RecordaLikeState(BaseModel):
    likes_count: int
    is_liked: bool


class RecordaRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    recorda_id: UUID
    user_id: UUID
    media_url: str
    media_type: str
    description: str | None
    deezer_track_id: str
    song_title: str
    song_artist_name: str
    song_cover_url: str
    song_preview_url: str | None
    song_genre_name: str | None
    created_at: datetime
    theme: RecordaThemeRead | None = None

    @model_validator(mode="after")
    def _serve_preview_through_api(self) -> "RecordaRead":
        # The stored Deezer link expires; responses carry the API route that renews it.
        self.song_preview_url = public_preview_url(
            self.deezer_track_id, self.song_preview_url
        )
        return self


class RecordaAuthor(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: UUID
    username: str
    avatar_url: str | None


class RecordaDetail(BaseModel):
    recorda_id: UUID
    author: RecordaAuthor
    media_url: str
    media_type: str
    description: str | None
    deezer_track_id: str
    song_title: str
    song_artist_name: str
    song_cover_url: str
    song_preview_url: str | None
    song_genre_name: str | None
    created_at: datetime  # Data de Publicação
    is_liked: bool
    likes_count: int
    mentioned_users: list[RecordaAuthor] = Field(default_factory=list)
    theme: RecordaThemeRead | None = None


class RecordaGridItem(BaseModel):
    """Item enxuto para a grade do perfil — só miniatura, sem curtidas nem descrição."""

    recorda_id: UUID
    media_url: str
    media_type: MediaType
    song_title: str
    song_artist_name: str
    song_cover_url: str
    created_at: datetime


class RecordaGridPage(BaseModel):
    """Página paginada por cursor da grade de Recordas de um perfil."""

    items: list[RecordaGridItem]
    next_cursor: str | None = None
