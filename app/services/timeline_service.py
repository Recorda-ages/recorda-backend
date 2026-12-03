"""Feed com recordas e respostas de Trends (GET /feed/timeline).

Duas consultas, uma por fonte, com as regras de visibilidade que já existem.
Cada uma traz `limit + 1` itens a partir do mesmo cursor `(created_at, id)`, e
a junção é feita aqui, na mesma ordem decrescente. Como a comparação por tupla
vale para as duas fontes, a paginação não pula nem repete itens.
"""

from typing import Literal
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import settings
from app.repositories import general_feed_repository
from app.repositories import trend_repository as trend_repository
from app.repositories.feed_repository import apply_cursor, get_following_feed_query
from app.schemas.trend import TimelineItem, TimelinePage
from app.services import trend_service
from app.services.feed_service import (
    _decode_cursor,
    _encode_cursor,
    _to_feed_item,
    attach_mentions,
)
from app.services.general_feed_service import _get_eligible_author_ids

Scope = Literal["following", "general"]


def get_timeline(
    db: Session,
    current_user_id: UUID,
    *,
    scope: Scope,
    cursor: str | None,
    limit: int,
) -> TimelinePage:
    """Levanta InvalidCursorError se o cursor for inválido."""
    cursor_created_at = cursor_id = None
    if cursor is not None:
        cursor_created_at, cursor_id = _decode_cursor(cursor)

    author_ids = (
        _get_eligible_author_ids(db, current_user_id) if scope == "general" else None
    )

    if author_ids is None:
        recorda_query = get_following_feed_query(current_user_id)
    else:
        recorda_query = general_feed_repository.get_general_feed_query(
            current_user_id, author_ids
        )
    recorda_rows = db.execute(
        apply_cursor(recorda_query, cursor_created_at, cursor_id).limit(limit + 1)
    ).all()
    entries = [
        (row.Recorda.created_at, row.Recorda.recorda_id, "RECORDA", row)
        for row in recorda_rows
    ]

    if settings.trends_enabled:
        trend_query = trend_repository.responses_query(
            current_user_id,
            author_ids=author_ids,
            following_only=author_ids is None,
        )
        trend_rows = db.execute(
            trend_repository.apply_cursor(
                trend_query, cursor_created_at, cursor_id
            ).limit(limit + 1)
        ).all()
        entries += [
            (
                row.TrendResponse.created_at,
                row.TrendResponse.response_id,
                "TREND_RESPONSE",
                row,
            )
            for row in trend_rows
        ]

    entries.sort(key=lambda entry: (entry[0], entry[1]), reverse=True)
    page = entries[:limit]

    recordas = attach_mentions(
        db, [_to_feed_item(row) for *_, kind, row in page if kind == "RECORDA"]
    )
    responses = trend_service.hydrate(
        db, [row for *_, kind, row in page if kind == "TREND_RESPONSE"], current_user_id
    )
    recordas_by_id = {item.recorda_id: item for item in recordas}
    responses_by_id = {item.response_id: item for item in responses}

    items = [
        TimelineItem(kind="RECORDA", recorda=recordas_by_id[item_id])
        if kind == "RECORDA"
        else TimelineItem(
            kind="TREND_RESPONSE", trend_response=responses_by_id[item_id]
        )
        for _, item_id, kind, _ in page
    ]

    next_cursor = None
    if len(entries) > limit and page:
        last_created_at, last_id, *_ = page[-1]
        next_cursor = _encode_cursor(last_created_at, last_id)
    return TimelinePage(items=items, next_cursor=next_cursor)
