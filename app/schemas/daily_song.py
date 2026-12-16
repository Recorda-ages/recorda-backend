"""Adivinha o som (rotas /games/daily-song)."""

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

GuessResult = Literal["wrong", "skip", "artist", "correct"]
GameStatus = Literal["playing", "won", "lost"]


class GuessTrack(BaseModel):
    deezer_track_id: str
    title: str
    artist: str


class Guess(BaseModel):
    result: GuessResult
    track: GuessTrack | None = Field(default=None, description="Nulo quando pulou")


class Answer(BaseModel):
    deezer_track_id: str
    title: str
    artist: str
    album_title: str | None = None
    cover_url: str | None = None


class DailySongToday(BaseModel):
    game_number: int
    game_date: date
    clip_seconds: list[int]
    status: GameStatus
    attempts_used: int = Field(ge=0, le=6, description="Pulos contam")
    unlocked_seconds: int
    guesses: list[Guess]
    answer: Answer | None = Field(
        default=None, description="Só quando a partida acabou; nunca antes"
    )
    next_game_at: datetime = Field(description="Próxima meia-noite de São Paulo")


class GuessResponse(DailySongToday):
    last_result: GuessResult


class GuessCreate(BaseModel):
    """Um palpite (`deezer_track_id`) ou um pulo (`skip: true`), nunca os dois."""

    model_config = ConfigDict(extra="forbid")

    deezer_track_id: str | None = Field(default=None, pattern=r"^\d{1,20}$")
    skip: Literal[True] | None = None

    @model_validator(mode="after")
    def exactly_one(self) -> "GuessCreate":
        if (self.deezer_track_id is None) == (self.skip is None):
            raise ValueError("Envie deezer_track_id ou skip: true, apenas um deles.")
        return self


class FriendUser(BaseModel):
    user_id: UUID
    username: str
    profile_picture_url: str | None = None


class FriendPlay(BaseModel):
    user: FriendUser
    status: GameStatus
    attempts_used: int
    results: list[GuessResult] = Field(description="Só as cores, sem as músicas")


class FriendPlayList(BaseModel):
    items: list[FriendPlay]


class DailySongStats(BaseModel):
    played: int
    won: int
    win_rate: int = Field(ge=0, le=100, description="Porcentagem arredondada")
    current_streak: int
    best_streak: int
    distribution: list[int] = Field(
        description="Vitórias por número de tentativas, de 1 a 6"
    )
