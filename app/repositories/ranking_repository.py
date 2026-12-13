"""Contagem de Recordas por autor para o ranking."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.models.app_user import AppUser
from app.models.follow import STATUS_ACCEPTED, Follow
from app.models.recorda import Recorda
from app.repositories._query import only_active_users


def _followed_condition(current_user_id: UUID):
    return (
        select(Follow.follow_id)
        .where(
            Follow.follower_id == current_user_id,
            Follow.following_id == AppUser.user_id,
            Follow.status == STATUS_ACCEPTED,
        )
        .exists()
    )


def count_recordas_by_author(
    db: Session,
    current_user_id: UUID,
    *,
    friends_only: bool,
    start: datetime | None,
    end: datetime,
) -> list[tuple[AppUser, int]]:
    """Autores com ao menos uma Recorda viva em [start, end), com a contagem.

    Amigos: a própria pessoa e quem ela segue com pedido aceito.
    Todos: além desses, as contas públicas. Uma conta privada só aparece para
    quem a segue, como no resto do app.
    """
    is_me = AppUser.user_id == current_user_id
    if friends_only:
        visible = or_(is_me, _followed_condition(current_user_id))
    else:
        visible = or_(
            is_me, AppUser.is_private.is_(False), _followed_condition(current_user_id)
        )

    count = func.count(Recorda.recorda_id).label("recordas_count")
    stmt = (
        select(AppUser, count)
        .join(Recorda, Recorda.user_id == AppUser.user_id)
        .where(
            visible,
            Recorda.deleted_at.is_(None),
            Recorda.created_at < end,
        )
        .group_by(AppUser.user_id)
    )
    if start is not None:
        stmt = stmt.where(Recorda.created_at >= start)
    stmt = only_active_users(stmt)
    return [(user, int(total)) for user, total in db.execute(stmt).all()]
