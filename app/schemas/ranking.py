"""Ranking de quem mais publicou Recordas (GET /rankings)."""

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, Field


class RankingPeriod(StrEnum):
    WEEK = "week"
    MONTH = "month"
    ALL = "all"


class RankingScope(StrEnum):
    FRIENDS = "friends"
    ALL = "all"


class RankingEntry(BaseModel):
    position: int = Field(ge=1, description="Empates dividem a posição (1, 1, 3)")
    user_id: UUID
    username: str
    name: str
    profile_picture_url: str | None = None
    recordas_count: int = Field(ge=1)
    position_change: int | None = Field(
        default=None,
        description=(
            "Posições ganhas (positivo) ou perdidas desde o período anterior; "
            "nulo em 'all' ou quando a pessoa não estava no ranking anterior"
        ),
    )


class RankingMe(BaseModel):
    user_id: UUID
    username: str
    name: str
    profile_picture_url: str | None = None
    position: int | None = Field(
        default=None, description="Nulo quando a pessoa ainda não publicou no período"
    )
    recordas_count: int = Field(ge=0)
    position_change: int | None = None


class RankingResponse(BaseModel):
    period: RankingPeriod
    scope: RankingScope
    entries: list[RankingEntry]
    me: RankingMe
