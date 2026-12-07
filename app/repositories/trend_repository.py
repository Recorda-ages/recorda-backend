"""Consultas de Trends, respostas, itens, curtidas e comentários."""

from collections.abc import Collection
from datetime import date, datetime
from uuid import UUID

from sqlalchemy import Select, case, exists, func, or_, select, tuple_
from sqlalchemy import delete as delete_stmt
from sqlalchemy.orm import Session

from app.models import (
    AppUser,
    Notification,
    Trend,
    TrendResponse,
    TrendResponseComment,
    TrendResponseItem,
    TrendResponseLike,
    TrendWeek,
)
from app.models.follow import STATUS_ACCEPTED, Follow
from app.repositories._query import (
    insert_ignoring_conflicts,
    only_active_users,
    only_live,
)
from app.repositories.general_feed_repository import _is_accepted_follower_condition

# ---------------------------------------------------------------- Trends


def get_live_trend(db: Session, trend_id: UUID) -> Trend | None:
    stmt = select(Trend).where(Trend.trend_id == trend_id)
    return db.scalars(only_live(stmt, Trend)).first()


def get_trends(db: Session, trend_ids: Collection[UUID]) -> dict[UUID, Trend]:
    if not trend_ids:
        return {}
    stmt = select(Trend).where(Trend.trend_id.in_(trend_ids))
    return {trend.trend_id: trend for trend in db.scalars(stmt)}


def next_queued_trend(db: Session, week: date) -> Trend | None:
    """Próxima Trend da fila semanal para a semana que começa em `week`.

    Só entram Trends sem criador (as do time). Quando um usuário puder criar
    Trends, elas ficam fora da fila até alguém escolhê-las para uma semana.
    As nunca publicadas vêm primeiro: as sazonais ainda válidas (`queue_until`)
    na frente, pela data-limite, e as outras na ordem do cadastro. Depois, a
    publicada há mais tempo, para a fila não acabar. Sazonais vencidas nunca
    voltam.
    """
    last_week = (
        select(TrendWeek.trend_id, func.max(TrendWeek.week_start).label("last_week"))
        .group_by(TrendWeek.trend_id)
        .subquery()
    )
    stmt = (
        select(Trend)
        .outerjoin(last_week, last_week.c.trend_id == Trend.trend_id)
        .where(
            Trend.deleted_at.is_(None),
            Trend.creator_id.is_(None),
            or_(Trend.queue_until.is_(None), Trend.queue_until >= week),
        )
        .order_by(
            last_week.c.last_week.asc().nulls_first(),
            Trend.queue_until.asc().nulls_last(),
            Trend.created_at,
            Trend.trend_id,
        )
        .limit(1)
    )
    return db.scalars(stmt).first()


def get_week_trend(db: Session, week_start: date) -> Trend | None:
    stmt = (
        select(Trend)
        .join(TrendWeek, TrendWeek.trend_id == Trend.trend_id)
        .where(TrendWeek.week_start == week_start)
    )
    return db.scalars(stmt).first()


def assign_week(db: Session, week_start: date, trend_id: UUID) -> None:
    """Publica a Trend na semana; se outra requisição publicou antes, mantém a dela."""
    insert_ignoring_conflicts(
        db, TrendWeek, {"week_start": week_start, "trend_id": trend_id}, ["week_start"]
    )
    db.flush()


def get_released_trend(db: Session, trend_id: UUID, current_week: date) -> Trend | None:
    """Trend ativa já publicada em alguma semana até a atual."""
    released = (
        select(TrendWeek.week_start)
        .where(
            TrendWeek.trend_id == Trend.trend_id, TrendWeek.week_start <= current_week
        )
        .exists()
    )
    stmt = select(Trend).where(
        Trend.trend_id == trend_id, Trend.deleted_at.is_(None), released
    )
    return db.scalars(stmt).first()


def first_weeks(db: Session, trend_ids: Collection[UUID]) -> dict[UUID, date]:
    """Semana em que cada Trend foi publicada pela primeira vez."""
    if not trend_ids:
        return {}
    stmt = (
        select(TrendWeek.trend_id, func.min(TrendWeek.week_start))
        .where(TrendWeek.trend_id.in_(trend_ids))
        .group_by(TrendWeek.trend_id)
    )
    return dict(db.execute(stmt).all())


def released_trends(db: Session, current_week: date) -> list[tuple[Trend, date, date]]:
    """Trends ativas já publicadas, com a primeira e a última semana.

    Da que rodou mais recentemente para a mais antiga.
    """
    weeks = (
        select(
            TrendWeek.trend_id,
            func.min(TrendWeek.week_start).label("first_week"),
            func.max(TrendWeek.week_start).label("last_week"),
        )
        .where(TrendWeek.week_start <= current_week)
        .group_by(TrendWeek.trend_id)
        .subquery()
    )
    stmt = (
        select(Trend, weeks.c.first_week, weeks.c.last_week)
        .join(weeks, weeks.c.trend_id == Trend.trend_id)
        .where(Trend.deleted_at.is_(None))
        .order_by(weeks.c.last_week.desc(), Trend.trend_id)
    )
    return [(trend, first, last) for trend, first, last in db.execute(stmt).all()]


def count_responses_by_trend(
    db: Session, trend_ids: Collection[UUID]
) -> dict[UUID, int]:
    if not trend_ids:
        return {}
    stmt = (
        select(TrendResponse.trend_id, func.count())
        .join(AppUser, AppUser.user_id == TrendResponse.user_id)
        .where(TrendResponse.trend_id.in_(trend_ids))
        .group_by(TrendResponse.trend_id)
    )
    return dict(db.execute(only_active_users(only_live(stmt, TrendResponse))).all())


def live_response_ids_by_trend(
    db: Session, user_id: UUID, trend_ids: Collection[UUID]
) -> dict[UUID, UUID]:
    if not trend_ids:
        return {}
    stmt = select(TrendResponse.trend_id, TrendResponse.response_id).where(
        TrendResponse.user_id == user_id,
        TrendResponse.trend_id.in_(trend_ids),
        TrendResponse.deleted_at.is_(None),
    )
    return dict(db.execute(stmt).all())


def preview_images(
    db: Session, trend_ids: Collection[UUID], per_trend: int
) -> dict[UUID, list[str]]:
    """Capa do primeiro item das respostas mais recentes de cada Trend.

    Só capas de discos e artistas, sem autor: vale para qualquer conta.
    """
    if not trend_ids:
        return {}
    rank = (
        func.row_number()
        .over(
            partition_by=TrendResponse.trend_id,
            order_by=(TrendResponse.created_at.desc(), TrendResponse.response_id),
        )
        .label("rank")
    )
    ranked = only_active_users(
        only_live(
            select(TrendResponse.trend_id, TrendResponseItem.image_url, rank)
            .join(
                TrendResponseItem,
                TrendResponseItem.response_id == TrendResponse.response_id,
            )
            .join(AppUser, AppUser.user_id == TrendResponse.user_id)
            .where(
                TrendResponse.trend_id.in_(trend_ids),
                TrendResponseItem.position == 1,
            ),
            TrendResponse,
        )
    ).subquery()
    stmt = (
        select(ranked.c.trend_id, ranked.c.image_url)
        .where(ranked.c.rank <= per_trend)
        .order_by(ranked.c.trend_id, ranked.c.rank)
    )
    images: dict[UUID, list[str]] = {}
    for trend_id, image_url in db.execute(stmt).all():
        images.setdefault(trend_id, []).append(image_url)
    return images


# ------------------------------------------------------------- Respostas


def count_responses(db: Session, trend_id: UUID) -> int:
    stmt = (
        select(func.count())
        .select_from(TrendResponse)
        .join(AppUser, AppUser.user_id == TrendResponse.user_id)
        .where(TrendResponse.trend_id == trend_id)
    )
    return int(db.scalar(only_active_users(only_live(stmt, TrendResponse))) or 0)


def get_live_response_id(db: Session, *, user_id: UUID, trend_id: UUID) -> UUID | None:
    stmt = select(TrendResponse.response_id).where(
        TrendResponse.user_id == user_id,
        TrendResponse.trend_id == trend_id,
        TrendResponse.deleted_at.is_(None),
    )
    return db.scalars(stmt).first()


def get_live_response(db: Session, response_id: UUID) -> TrendResponse | None:
    stmt = select(TrendResponse).where(TrendResponse.response_id == response_id)
    return db.scalars(only_live(stmt, TrendResponse)).first()


def responses_query(
    viewer_id: UUID,
    *,
    trend_id: UUID | None = None,
    user_id: UUID | None = None,
    author_ids: Collection[UUID] | None = None,
    following_only: bool = False,
) -> Select:
    """Respostas ativas que `viewer_id` pode ver, da mais recente para a mais antiga.

    Mesma regra de privacidade do Feed: o próprio autor, conta pública ou
    seguidor aceito. Autores excluídos ou suspensos ficam de fora.
    """
    stmt = (
        select(TrendResponse, AppUser.username, AppUser.profile_picture_url)
        .join(AppUser, AppUser.user_id == TrendResponse.user_id)
        .join(Trend, Trend.trend_id == TrendResponse.trend_id)
        .where(
            TrendResponse.deleted_at.is_(None),
            Trend.deleted_at.is_(None),
            or_(
                AppUser.user_id == viewer_id,
                AppUser.is_private.is_(False),
                _is_accepted_follower_condition(viewer_id),
            ),
        )
        .order_by(TrendResponse.created_at.desc(), TrendResponse.response_id.desc())
    )
    if trend_id is not None:
        stmt = stmt.where(TrendResponse.trend_id == trend_id)
    if user_id is not None:
        stmt = stmt.where(TrendResponse.user_id == user_id)
    if author_ids is not None:
        stmt = stmt.where(TrendResponse.user_id.in_(author_ids))
    if following_only:
        followed = (
            select(Follow.follow_id)
            .where(
                Follow.follower_id == viewer_id,
                Follow.following_id == TrendResponse.user_id,
                Follow.status == STATUS_ACCEPTED,
            )
            .exists()
        )
        stmt = stmt.where(followed)
    return only_active_users(stmt)


def apply_cursor(
    query: Select, created_at: datetime | None, response_id: UUID | None
) -> Select:
    if created_at is None:
        return query
    return query.where(
        tuple_(TrendResponse.created_at, TrendResponse.response_id)
        < tuple_(created_at, response_id)
    )


def items_for(
    db: Session, response_ids: Collection[UUID]
) -> dict[UUID, list[TrendResponseItem]]:
    if not response_ids:
        return {}
    stmt = (
        select(TrendResponseItem)
        .where(TrendResponseItem.response_id.in_(response_ids))
        .order_by(TrendResponseItem.response_id, TrendResponseItem.position)
    )
    items: dict[UUID, list[TrendResponseItem]] = {}
    for item in db.scalars(stmt):
        items.setdefault(item.response_id, []).append(item)
    return items


def via_usernames(db: Session, via_ids: Collection[UUID]) -> dict[UUID, str]:
    """Autor de cada resposta de origem que ainda está ativa."""
    if not via_ids:
        return {}
    stmt = (
        select(TrendResponse.response_id, AppUser.username)
        .join(AppUser, AppUser.user_id == TrendResponse.user_id)
        .where(TrendResponse.response_id.in_(via_ids))
    )
    return dict(db.execute(only_active_users(only_live(stmt, TrendResponse))).all())


def soft_delete(db: Session, response: TrendResponse, deleted_at: datetime) -> None:
    response.deleted_at = deleted_at
    db.commit()


# -------------------------------------------------------------- Curtidas


def create_like_if_absent(db: Session, *, user_id: UUID, response_id: UUID) -> bool:
    dialect = db.bind.dialect.name if db.bind is not None else ""
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    elif dialect == "sqlite":
        from sqlalchemy.dialects.sqlite import insert
    else:
        raise RuntimeError(f"Unsupported database dialect for likes: {dialect}")

    statement = (
        insert(TrendResponseLike)
        .values(user_id=user_id, response_id=response_id)
        .on_conflict_do_nothing(index_elements=["user_id", "response_id"])
        .returning(TrendResponseLike.user_id)
    )
    return db.execute(statement).scalar_one_or_none() is not None


def delete_like(db: Session, *, user_id: UUID, response_id: UUID) -> None:
    db.execute(
        delete_stmt(TrendResponseLike).where(
            TrendResponseLike.user_id == user_id,
            TrendResponseLike.response_id == response_id,
        )
    )


def count_likes(db: Session, response_id: UUID) -> int:
    stmt = (
        select(func.count())
        .select_from(TrendResponseLike)
        .where(TrendResponseLike.response_id == response_id)
    )
    return int(db.scalar(stmt) or 0)


def summarize_likes(
    db: Session, response_ids: Collection[UUID], user_id: UUID
) -> dict[UUID, tuple[int, bool]]:
    if not response_ids:
        return {}
    stmt = (
        select(
            TrendResponseLike.response_id,
            func.count(),
            func.max(case((TrendResponseLike.user_id == user_id, 1), else_=0)),
        )
        .where(TrendResponseLike.response_id.in_(response_ids))
        .group_by(TrendResponseLike.response_id)
    )
    return {
        response_id: (count, bool(is_liked))
        for response_id, count, is_liked in db.execute(stmt)
    }


def is_liked(db: Session, *, user_id: UUID, response_id: UUID) -> bool:
    stmt = select(
        exists().where(
            TrendResponseLike.user_id == user_id,
            TrendResponseLike.response_id == response_id,
        )
    )
    return bool(db.scalar(stmt))


# ----------------------------------------------------------- Comentários


def get_comment(db: Session, comment_id: UUID) -> TrendResponseComment | None:
    stmt = select(TrendResponseComment).where(
        TrendResponseComment.comment_id == comment_id
    )
    return db.scalars(only_live(stmt, TrendResponseComment)).first()


def list_comments(db: Session, response_id: UUID):
    stmt = (
        select(TrendResponseComment, AppUser.username, AppUser.profile_picture_url)
        .join(AppUser, AppUser.user_id == TrendResponseComment.user_id)
        .where(
            TrendResponseComment.response_id == response_id,
            TrendResponseComment.deleted_at.is_(None),
        )
        .order_by(TrendResponseComment.created_at, TrendResponseComment.comment_id)
    )
    return db.execute(only_active_users(stmt)).all()


def count_comments(db: Session, response_ids: Collection[UUID]) -> dict[UUID, int]:
    if not response_ids:
        return {}
    stmt = (
        select(TrendResponseComment.response_id, func.count())
        .join(AppUser, AppUser.user_id == TrendResponseComment.user_id)
        .where(TrendResponseComment.response_id.in_(response_ids))
        .group_by(TrendResponseComment.response_id)
    )
    return dict(
        db.execute(only_active_users(only_live(stmt, TrendResponseComment))).all()
    )


def delete_comment(db: Session, comment: TrendResponseComment) -> None:
    db.execute(
        delete_stmt(Notification).where(Notification.comment_id == comment.comment_id)
    )
    db.delete(comment)
    db.commit()
