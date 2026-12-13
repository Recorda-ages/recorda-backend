"""Ranking de quem mais publicou Recordas na semana, no mês ou desde sempre.

Semana e mês seguem o calendário de São Paulo: a semana começa na segunda.
A variação de posição compara com a semana ou o mês anterior.
"""

from datetime import date, datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.time import (
    local_midnight_utc,
    local_month_bounds,
    local_today,
    now_utc,
    week_start,
)
from app.models.app_user import AppUser
from app.repositories import ranking_repository
from app.schemas.ranking import (
    RankingEntry,
    RankingMe,
    RankingPeriod,
    RankingResponse,
    RankingScope,
)

Window = tuple[datetime | None, datetime]


def _windows(period: RankingPeriod, today: date) -> tuple[Window, Window | None]:
    """O período atual (até agora) e o anterior completo, quando existe."""
    if period == RankingPeriod.WEEK:
        start = week_start(today)
        current = local_midnight_utc(start)
        previous = local_midnight_utc(start - timedelta(days=7))
        return (current, now_utc()), (previous, current)
    if period == RankingPeriod.MONTH:
        current, _ = local_month_bounds(today.year, today.month)
        prev_year, prev_month = (
            (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        )
        previous, _ = local_month_bounds(prev_year, prev_month)
        return (current, now_utc()), (previous, current)
    return (None, now_utc()), None


def _rank(rows: list[tuple[AppUser, int]]) -> list[tuple[int, AppUser, int]]:
    """Mais Recordas primeiro; empate divide a posição e desempata pelo @."""
    ordered = sorted(rows, key=lambda row: (-row[1], row[0].username.lower()))
    ranked: list[tuple[int, AppUser, int]] = []
    for index, (user, total) in enumerate(ordered):
        tied = ranked and ranked[-1][2] == total
        position = ranked[-1][0] if tied else index + 1
        ranked.append((position, user, total))
    return ranked


def get_ranking(
    db: Session,
    current_user: AppUser,
    period: RankingPeriod,
    scope: RankingScope,
    limit: int,
) -> RankingResponse:
    current_user_id = current_user.user_id
    current_window, previous_window = _windows(period, local_today())
    friends_only = scope == RankingScope.FRIENDS

    def ranked_in(window: Window):
        start, end = window
        return _rank(
            ranking_repository.count_recordas_by_author(
                db, current_user_id, friends_only=friends_only, start=start, end=end
            )
        )

    current = ranked_in(current_window)
    previous_positions = (
        {user.user_id: position for position, user, _ in ranked_in(previous_window)}
        if previous_window
        else {}
    )

    def change(user_id: UUID, position: int) -> int | None:
        before = previous_positions.get(user_id)
        return None if before is None else before - position

    entries = [
        RankingEntry(
            position=position,
            user_id=user.user_id,
            username=user.username,
            name=user.name,
            profile_picture_url=user.profile_picture_url,
            recordas_count=total,
            position_change=change(user.user_id, position),
        )
        for position, user, total in current[:limit]
    ]

    mine = next((row for row in current if row[1].user_id == current_user_id), None)
    identity = {
        "name": current_user.name,
        "profile_picture_url": current_user.profile_picture_url,
        "user_id": current_user_id,
        "username": current_user.username,
    }
    me = (
        RankingMe(
            **identity,
            position=mine[0],
            recordas_count=mine[2],
            position_change=change(current_user_id, mine[0]),
        )
        if mine
        else RankingMe(**identity, recordas_count=0)
    )

    return RankingResponse(period=period, scope=scope, entries=entries, me=me)
