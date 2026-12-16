"""Regras das Trends: sorteio, página da Trend, respostas, curtidas e comentários."""

from collections.abc import Sequence
from datetime import date, timedelta
from uuid import UUID

import httpx
from sqlalchemy.engine import Row
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.time import local_midnight_utc, local_today, now_utc, week_start
from app.models import (
    AppUser,
    Trend,
    TrendResponse,
    TrendResponseComment,
    TrendResponseItem,
)
from app.models.app_user import STATUS_ACTIVE
from app.models.notification import (
    TYPE_TREND_COMMENT,
    TYPE_TREND_LIKE,
    TYPE_TREND_RESPONSE,
)
from app.models.trend import (
    ITEM_MIXED,
    LAYOUT_GRID,
    LAYOUT_HERO,
    LAYOUT_LIST,
)
from app.repositories import notification_repository, user_repository
from app.repositories import trend_repository as repository
from app.schemas.comment import CommentRead
from app.schemas.feed import FeedAuthor
from app.schemas.recorda import RecordaLikeState
from app.schemas.trend import (
    CurrentTrend,
    TrendDetail,
    TrendHistory,
    TrendHistoryItem,
    TrendRead,
    TrendResponseCreate,
    TrendResponseItemRead,
    TrendResponsePage,
    TrendResponseRead,
    TrendResponseVia,
)
from app.services import music_service, profile_service
from app.services.feed_service import _decode_cursor, _encode_cursor

FOLLOWING_PREVIEW_LIMIT = 10
HISTORY_PREVIEW_IMAGES = 3

ALLOWED_LAYOUTS = {
    1: {LAYOUT_HERO},
    3: {LAYOUT_LIST},
    4: {LAYOUT_GRID, LAYOUT_LIST},
    5: {LAYOUT_LIST},
    6: {LAYOUT_GRID, LAYOUT_LIST},
}


class TrendNotFoundError(Exception):
    """Trend inexistente ou removida."""


class TrendResponseNotFoundError(Exception):
    """Resposta inexistente, apagada ou de autor inativo."""


class TrendResponseAccessDeniedError(Exception):
    """Resposta de conta privada que o usuário não segue."""


class TrendResponseConflictError(Exception):
    """O usuário já tem uma resposta ativa para esta Trend."""


class InvalidTrendResponseError(Exception):
    """Itens, layout ou referência incompatíveis com a Trend."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class NotTrendResponseOwnerError(Exception):
    """Só o autor pode apagar a resposta; comentários, autor ou dono do post."""


# ---------------------------------------------------------------- Trends


def to_trend_read(trend: Trend, week_start: date | None = None) -> TrendRead:
    return TrendRead(
        trend_id=trend.trend_id,
        title=trend.title,
        prompt=trend.prompt,
        item_type=trend.item_type,
        item_count=trend.item_count,
        scope_deezer_artist_id=trend.scope_deezer_artist_id,
        scope_artist_name=trend.scope_artist_name,
        week_start=week_start,
    )


def ensure_current_week(db: Session) -> tuple[date, Trend]:
    """Trend da semana atual; publica a próxima da fila se a semana estiver vazia."""
    current_week = week_start(local_today())
    trend = repository.get_week_trend(db, current_week)
    if trend is None:
        queued = repository.next_queued_trend(db, current_week)
        if queued is None:
            raise TrendNotFoundError
        repository.assign_week(db, current_week, queued.trend_id)
        db.commit()
        trend = repository.get_week_trend(db, current_week)
    return current_week, trend


def get_current_trend(db: Session, viewer: AppUser | None) -> CurrentTrend:
    """A Trend da semana, a mesma para todos (é a do primeiro acesso também)."""
    current_week, trend = ensure_current_week(db)
    detail = get_trend_detail(db, trend.trend_id, viewer)
    return CurrentTrend(
        **detail.model_dump(),
        next_trend_at=local_midnight_utc(current_week + timedelta(days=7)),
    )


def list_history(db: Session, viewer: AppUser) -> TrendHistory:
    """Todas as Trends já publicadas, a da semana primeiro. Todas aceitam resposta."""
    current_week, current = ensure_current_week(db)
    released = repository.released_trends(db, current_week)
    trend_ids = [trend.trend_id for trend, _, _ in released]
    counts = repository.count_responses_by_trend(db, trend_ids)
    mine = repository.live_response_ids_by_trend(db, viewer.user_id, trend_ids)
    images = repository.preview_images(db, trend_ids, HISTORY_PREVIEW_IMAGES)
    items = [
        TrendHistoryItem(
            **to_trend_read(trend, first_week).model_dump(),
            last_week_start=last_week,
            is_current=trend.trend_id == current.trend_id,
            responses_count=counts.get(trend.trend_id, 0),
            my_response_id=mine.get(trend.trend_id),
            preview_images=images.get(trend.trend_id, []),
        )
        for trend, first_week, last_week in released
    ]
    # A da semana sempre no topo, mesmo que tenha rodado antes em outra semana.
    items.sort(key=lambda item: not item.is_current)
    return TrendHistory(items=items)


def get_trend_detail(
    db: Session, trend_id: UUID, viewer: AppUser | None
) -> TrendDetail:
    """Página da Trend. Visitante (viewer None) vê só a definição e a contagem."""
    trend = _get_trend(db, trend_id)
    first_week = repository.first_weeks(db, [trend.trend_id]).get(trend.trend_id)
    detail = TrendDetail(
        **to_trend_read(trend, first_week).model_dump(),
        responses_count=repository.count_responses(db, trend_id),
        my_response_id=None,
        following_responses=[],
    )
    if viewer is None:
        return detail
    query = repository.responses_query(
        viewer.user_id, trend_id=trend_id, following_only=True
    ).limit(FOLLOWING_PREVIEW_LIMIT)
    detail.my_response_id = repository.get_live_response_id(
        db, user_id=viewer.user_id, trend_id=trend_id
    )
    detail.following_responses = hydrate(db, db.execute(query).all(), viewer.user_id)
    return detail


def list_trend_responses(
    db: Session,
    trend_id: UUID,
    viewer: AppUser,
    *,
    cursor: str | None,
    limit: int,
    following_only: bool,
) -> TrendResponsePage:
    cursor_values = _decode_cursor(cursor) if cursor else (None, None)
    _get_trend(db, trend_id)
    query = repository.responses_query(
        viewer.user_id, trend_id=trend_id, following_only=following_only
    )
    return _page(db, query, cursor_values, limit, viewer.user_id)


def list_user_responses(
    db: Session, owner_id: UUID, viewer: AppUser, *, cursor: str | None, limit: int
) -> TrendResponsePage:
    """Aba "Trends" do perfil, com a mesma privacidade da grade de recordas."""
    owner = profile_service.get_active_owner(db, owner_id)
    profile_service.authorize_content_access(db, owner, viewer)
    cursor_values = _decode_cursor(cursor) if cursor else (None, None)
    query = repository.responses_query(viewer.user_id, user_id=owner_id)
    return _page(db, query, cursor_values, limit, viewer.user_id)


def _page(db, query, cursor_values, limit, viewer_id) -> TrendResponsePage:
    query = repository.apply_cursor(query, *cursor_values).limit(limit + 1)
    rows = db.execute(query).all()
    page_rows = rows[:limit]
    next_cursor = None
    if len(rows) > limit and page_rows:
        last = page_rows[-1].TrendResponse
        next_cursor = _encode_cursor(last.created_at, last.response_id)
    return TrendResponsePage(
        items=hydrate(db, page_rows, viewer_id), next_cursor=next_cursor
    )


def _get_trend(db: Session, trend_id: UUID) -> Trend:
    """Trend já publicada. As da fila ainda não existem para os usuários."""
    current_week, _ = ensure_current_week(db)
    trend = repository.get_released_trend(db, trend_id, current_week)
    if trend is None:
        raise TrendNotFoundError
    return trend


# ------------------------------------------------------------- Respostas


def create_response(
    db: Session,
    trend_id: UUID,
    author: AppUser,
    body: TrendResponseCreate,
    client: httpx.Client,
) -> TrendResponseRead:
    """Valida, busca os itens no Deezer e grava a resposta com a cópia deles.

    Levanta MusicUnavailableError antes de gravar qualquer coisa se o Deezer
    não responder.
    """
    trend = _get_trend(db, trend_id)
    _validate_shape(trend, body)
    via = _validate_via(db, trend, author, body.via_response_id)
    if repository.get_live_response_id(db, user_id=author.user_id, trend_id=trend_id):
        raise TrendResponseConflictError

    snapshots = []
    for position, item in enumerate(body.items, start=1):
        try:
            snapshot = music_service.get_item_snapshot(
                client, item.item_type, item.deezer_id
            )
        except music_service.MusicItemNotFoundError as exc:
            raise InvalidTrendResponseError(
                f"Item {position} não encontrado no Deezer."
            ) from exc
        if (
            trend.scope_deezer_artist_id
            and trend.scope_deezer_artist_id not in snapshot.artist_ids
        ):
            raise InvalidTrendResponseError(
                f"Item {position} não é de {trend.scope_artist_name or 'o artista'}."
            )
        snapshots.append((position, item, snapshot))

    response = TrendResponse(
        trend_id=trend_id,
        user_id=author.user_id,
        theme=body.theme,
        layout=body.layout,
        show_names=body.show_names,
        via_response_id=via.response_id if via else None,
    )
    db.add(response)
    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise TrendResponseConflictError from exc
    db.add_all(
        TrendResponseItem(
            response_id=response.response_id,
            position=position,
            item_type=item.item_type,
            deezer_id=item.deezer_id,
            title=snapshot.title,
            subtitle=snapshot.subtitle,
            image_url=snapshot.image_url,
        )
        for position, item, snapshot in snapshots
    )
    if via is not None:
        notification_repository.create_trend(
            db,
            type_=TYPE_TREND_RESPONSE,
            recipient_id=via.user_id,
            sender_id=author.user_id,
            trend_response_id=response.response_id,
        )
    db.commit()
    return get_response(db, response.response_id, author)


def _validate_shape(trend: Trend, body: TrendResponseCreate) -> None:
    if len(body.items) != trend.item_count:
        raise InvalidTrendResponseError(
            f"Esta Trend pede exatamente {trend.item_count} itens."
        )
    if trend.item_type != ITEM_MIXED and any(
        item.item_type != trend.item_type for item in body.items
    ):
        raise InvalidTrendResponseError("Tipo de item diferente do pedido pela Trend.")
    picks = {(item.item_type, item.deezer_id) for item in body.items}
    if len(picks) != len(body.items):
        raise InvalidTrendResponseError("O mesmo item foi escolhido mais de uma vez.")
    if body.layout not in ALLOWED_LAYOUTS[trend.item_count]:
        raise InvalidTrendResponseError("Layout indisponível para esta quantidade.")


def _validate_via(
    db: Session, trend: Trend, author: AppUser, via_id: UUID | None
) -> TrendResponse | None:
    if via_id is None:
        return None
    via = repository.get_live_response(db, via_id)
    if via is None or via.trend_id != trend.trend_id or via.user_id == author.user_id:
        raise InvalidTrendResponseError("Resposta de origem inválida.")
    via_author = user_repository.get_by_id(db, via.user_id)
    if (
        via_author is None
        or via_author.status != STATUS_ACTIVE
        or not profile_service.can_view_content(db, via_author, author)
    ):
        raise InvalidTrendResponseError("Resposta de origem inválida.")
    return via


def get_response(db: Session, response_id: UUID, viewer: AppUser) -> TrendResponseRead:
    response = get_viewable_response(db, response_id, viewer)
    query = repository.responses_query(viewer.user_id).where(
        TrendResponse.response_id == response.response_id
    )
    return hydrate(db, db.execute(query).all(), viewer.user_id)[0]


def get_viewable_response(
    db: Session, response_id: UUID, viewer: AppUser
) -> TrendResponse:
    response = repository.get_live_response(db, response_id)
    if response is None or repository.get_live_trend(db, response.trend_id) is None:
        raise TrendResponseNotFoundError
    author = user_repository.get_by_id(db, response.user_id)
    if author is None or author.status != STATUS_ACTIVE:
        raise TrendResponseNotFoundError
    if not profile_service.can_view_content(db, author, viewer):
        raise TrendResponseAccessDeniedError
    return response


def delete_response(db: Session, response_id: UUID, viewer: AppUser) -> None:
    response = repository.get_live_response(db, response_id)
    if response is None:
        raise TrendResponseNotFoundError
    if response.user_id != viewer.user_id:
        raise NotTrendResponseOwnerError
    repository.soft_delete(db, response, now_utc())


def hydrate(
    db: Session, rows: Sequence[Row], viewer_id: UUID
) -> list[TrendResponseRead]:
    """Monta as respostas em lote: itens, Trend, origem, curtidas e comentários."""
    if not rows:
        return []
    responses = [row.TrendResponse for row in rows]
    ids = [r.response_id for r in responses]
    trends = repository.get_trends(db, {r.trend_id for r in responses})
    weeks = repository.first_weeks(db, trends.keys())
    items = repository.items_for(db, ids)
    likes = repository.summarize_likes(db, ids, viewer_id)
    comments = repository.count_comments(db, ids)
    vias = repository.via_usernames(
        db, {r.via_response_id for r in responses if r.via_response_id}
    )

    result = []
    for row, response in zip(rows, responses, strict=True):
        likes_count, is_liked = likes.get(response.response_id, (0, False))
        via_username = vias.get(response.via_response_id)
        result.append(
            TrendResponseRead(
                response_id=response.response_id,
                trend=to_trend_read(
                    trends[response.trend_id], weeks.get(response.trend_id)
                ),
                author=FeedAuthor(
                    user_id=response.user_id,
                    username=row.username,
                    profile_picture_url=row.profile_picture_url,
                ),
                theme=response.theme,
                layout=response.layout,
                show_names=response.show_names,
                items=[
                    TrendResponseItemRead(
                        position=item.position,
                        item_type=item.item_type,
                        deezer_id=item.deezer_id,
                        title=item.title,
                        subtitle=item.subtitle,
                        image_url=item.image_url,
                    )
                    for item in items.get(response.response_id, [])
                ],
                via=(
                    TrendResponseVia(
                        response_id=response.via_response_id, username=via_username
                    )
                    if via_username
                    else None
                ),
                likes_count=likes_count,
                is_liked=is_liked,
                comments_count=comments.get(response.response_id, 0),
                created_at=response.created_at,
            )
        )
    return result


# -------------------------------------------------------------- Curtidas


def like(db: Session, response_id: UUID, viewer: AppUser) -> RecordaLikeState:
    response = get_viewable_response(db, response_id, viewer)
    created = repository.create_like_if_absent(
        db, user_id=viewer.user_id, response_id=response_id
    )
    if created and response.user_id != viewer.user_id:
        notification_repository.create_trend(
            db,
            type_=TYPE_TREND_LIKE,
            recipient_id=response.user_id,
            sender_id=viewer.user_id,
            trend_response_id=response_id,
        )
    likes_count = repository.count_likes(db, response_id)
    db.commit()
    return RecordaLikeState(likes_count=likes_count, is_liked=True)


def unlike(db: Session, response_id: UUID, viewer: AppUser) -> RecordaLikeState:
    get_viewable_response(db, response_id, viewer)
    repository.delete_like(db, user_id=viewer.user_id, response_id=response_id)
    likes_count = repository.count_likes(db, response_id)
    db.commit()
    return RecordaLikeState(likes_count=likes_count, is_liked=False)


# ----------------------------------------------------------- Comentários


def list_comments(db: Session, response_id: UUID, viewer: AppUser) -> list[CommentRead]:
    get_viewable_response(db, response_id, viewer)
    return [
        CommentRead(
            comment_id=comment.comment_id,
            user_id=comment.user_id,
            username=username,
            avatar_url=avatar_url,
            content=comment.content,
            created_at=comment.created_at,
        )
        for comment, username, avatar_url in repository.list_comments(db, response_id)
    ]


def create_comment(
    db: Session, response_id: UUID, author: AppUser, content: str
) -> CommentRead:
    response = get_viewable_response(db, response_id, author)
    comment = TrendResponseComment(
        response_id=response_id, user_id=author.user_id, content=content
    )
    db.add(comment)
    db.flush()
    if response.user_id != author.user_id:
        notification_repository.create_trend(
            db,
            type_=TYPE_TREND_COMMENT,
            recipient_id=response.user_id,
            sender_id=author.user_id,
            trend_response_id=response_id,
            comment_id=comment.comment_id,
        )
    db.commit()
    db.refresh(comment)
    return CommentRead(
        comment_id=comment.comment_id,
        user_id=author.user_id,
        username=author.username,
        avatar_url=author.profile_picture_url,
        content=comment.content,
        created_at=comment.created_at,
    )


def delete_comment(
    db: Session, response_id: UUID, comment_id: UUID, viewer: AppUser
) -> None:
    comment = repository.get_comment(db, comment_id)
    if comment is None or comment.response_id != response_id:
        raise TrendResponseNotFoundError
    if comment.user_id != viewer.user_id:
        response = repository.get_live_response(db, response_id)
        if response is None or response.user_id != viewer.user_id:
            raise NotTrendResponseOwnerError
    repository.delete_comment(db, comment)
