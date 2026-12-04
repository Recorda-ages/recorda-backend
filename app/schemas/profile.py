from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

from app.schemas.music_preference import MusicItem

FollowStatus = Literal["seguindo", "solicitado", "nenhuma"]


class ProfileFavoriteSong(BaseModel):
    deezer_track_id: str
    title: str
    artist_name: str
    cover_url: str
    preview_url: str | None


class ProfileCounts(BaseModel):
    recordas: int
    followers: int
    following: int


class ProfileStreak(BaseModel):
    current_days: int
    published_today: bool


CoverMode = Literal["AUTO", "MUSIC", "PHOTO"]

COVER_MAX_IMAGES = 4


class ProfileCover(BaseModel):
    """Capa do perfil. Em AUTO o app monta a capa com a música do perfil."""

    mode: CoverMode
    image_urls: list[str]
    photo_url: str | None


class ProfileCoverUpdate(BaseModel):
    """Capa automática ou de até 4 imagens das músicas da pessoa.

    A foto própria vai por PUT /users/me/cover/photo.
    """

    mode: Literal["AUTO", "MUSIC"]
    image_urls: list[str] = Field(default_factory=list, max_length=COVER_MAX_IMAGES)


class ProfileRelationship(BaseModel):
    is_self: bool
    follow_status: FollowStatus
    follow_id: UUID | None


class ProfileRead(BaseModel):
    user_id: UUID
    name: str
    username: str
    profile_picture_url: str | None
    is_private: bool
    counts: ProfileCounts | None  # None: perfil privado na #109
    # Nulo só com allow_incomplete=true (conta criada pelo onboarding novo, sem música).
    favorite_song: ProfileFavoriteSong | None
    streak: ProfileStreak | None  # null até a #113
    relationship: ProfileRelationship
    can_view_content: bool
    cover: ProfileCover


class ProfileMusicTastes(BaseModel):
    """Artistas e gêneros favoritos exibidos como chips no cabeçalho do perfil."""

    artists: list[MusicItem]
    genres: list[MusicItem]
