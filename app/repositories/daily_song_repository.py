"""Consultas do Adivinha o som."""

from datetime import date, datetime
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import AppUser, DailySongGame, DailySongPlay, Recorda
from app.models.follow import STATUS_ACCEPTED, Follow
from app.repositories._query import only_active_users


def get_game_by_date(db: Session, game_date: date) -> DailySongGame | None:
    return db.scalar(select(DailySongGame).where(DailySongGame.game_date == game_date))


def next_game_number(db: Session) -> int:
    return (db.scalar(select(func.max(DailySongGame.game_number))) or 0) + 1


def track_ids_used_since(db: Session, since: date) -> set[str]:
    stmt = select(DailySongGame.deezer_track_id).where(DailySongGame.game_date >= since)
    return set(db.scalars(stmt).all())


def most_posted_track_ids(db: Session, since: datetime, limit: int) -> list[str]:
    """Músicas com prévia mais usadas em Recordas vivas desde `since`.

    Empates saem pelo id, para a lista ser a mesma em qualquer consulta.
    """
    total = func.count(Recorda.recorda_id)
    stmt = (
        select(Recorda.deezer_track_id)
        .where(
            Recorda.deleted_at.is_(None),
            Recorda.created_at >= since,
            Recorda.song_preview_url.is_not(None),
            Recorda.song_preview_url != "",
        )
        .group_by(Recorda.deezer_track_id)
        .order_by(total.desc(), Recorda.deezer_track_id)
        .limit(limit)
    )
    return list(db.scalars(stmt).all())


def get_play(
    db: Session, game_id: UUID, user_id: UUID, *, for_update: bool = False
) -> DailySongPlay | None:
    stmt = select(DailySongPlay).where(
        DailySongPlay.game_id == game_id, DailySongPlay.user_id == user_id
    )
    if for_update:
        stmt = stmt.with_for_update()
    return db.scalar(stmt)


def friend_plays(
    db: Session, game_id: UUID, user_id: UUID
) -> list[tuple[AppUser, DailySongPlay]]:
    """Partidas do jogo de quem `user_id` segue (pedido aceito), mais recentes antes."""
    stmt = (
        select(AppUser, DailySongPlay)
        .join(DailySongPlay, DailySongPlay.user_id == AppUser.user_id)
        .join(Follow, Follow.following_id == AppUser.user_id)
        .where(
            Follow.follower_id == user_id,
            Follow.status == STATUS_ACCEPTED,
            DailySongPlay.game_id == game_id,
            DailySongPlay.attempts_used > 0,
        )
        .order_by(DailySongPlay.updated_at.desc(), AppUser.username)
    )
    stmt = only_active_users(stmt)
    return [(user, play) for user, play in db.execute(stmt).all()]


def plays_with_dates(db: Session, user_id: UUID) -> list[tuple[date, DailySongPlay]]:
    """Todas as partidas da pessoa com o dia do jogo, da mais antiga à mais nova."""
    stmt = (
        select(DailySongGame.game_date, DailySongPlay)
        .join(DailySongGame, DailySongGame.game_id == DailySongPlay.game_id)
        .where(DailySongPlay.user_id == user_id)
        .order_by(DailySongGame.game_date)
    )
    return [(game_date, play) for game_date, play in db.execute(stmt).all()]
