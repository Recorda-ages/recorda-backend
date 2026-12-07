"""Trends: sorteio, página da Trend, respostas, curtidas e comentários.

Todas as rotas respondem 404 enquanto TRENDS_ENABLED estiver desligado; o app
esconde a área de Trends quando GET /trends/current responde 404.
"""

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Literal
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user, get_optional_current_user
from app.core.config import settings
from app.core.http import get_deezer_client
from app.db.session import get_db
from app.models import AppUser
from app.schemas.comment import CommentCreate, CommentRead
from app.schemas.recorda import RecordaLikeState
from app.schemas.trend import (
    CurrentTrend,
    TimelinePage,
    TrendDetail,
    TrendHistory,
    TrendResponseCreate,
    TrendResponsePage,
    TrendResponseRead,
)
from app.services import music_service, timeline_service, trend_service
from app.services.feed_service import InvalidCursorError
from app.services.profile_service import PrivateAccountError, UserNotFoundError

TRENDS_DISABLED_MESSAGE = "Trends indisponíveis."


def require_trends_enabled() -> None:
    if not settings.trends_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, TRENDS_DISABLED_MESSAGE)


router = APIRouter(
    prefix="/trends",
    tags=["trends"],
    dependencies=[Depends(require_trends_enabled)],
)
responses_router = APIRouter(
    prefix="/trend-responses",
    tags=["trends"],
    dependencies=[Depends(require_trends_enabled)],
)
user_responses_router = APIRouter(
    prefix="/users",
    tags=["trends"],
    dependencies=[Depends(require_trends_enabled)],
)
timeline_router = APIRouter(prefix="/feed", tags=["feed"])

ERRORS: dict[type[Exception], tuple[int, str]] = {
    trend_service.TrendNotFoundError: (404, "Trend não encontrada."),
    trend_service.TrendResponseNotFoundError: (404, "Resposta não encontrada."),
    trend_service.TrendResponseAccessDeniedError: (403, "Esta conta é privada."),
    trend_service.TrendResponseConflictError: (
        409,
        "Você já respondeu esta Trend. Apague a sua resposta para postar outra.",
    ),
    trend_service.NotTrendResponseOwnerError: (
        403,
        "Você não tem permissão para apagar isto.",
    ),
    music_service.MusicUnavailableError: (502, music_service.MUSIC_UNAVAILABLE_MESSAGE),
    InvalidCursorError: (400, "Cursor inválido."),
    UserNotFoundError: (404, "Usuário não encontrado."),
    PrivateAccountError: (403, "Esta conta é privada."),
}


@contextmanager
def _http_errors() -> Iterator[None]:
    try:
        yield
    except trend_service.InvalidTrendResponseError as exc:
        raise HTTPException(422, exc.message) from exc
    except tuple(ERRORS) as exc:
        code, detail = ERRORS[type(exc)]
        raise HTTPException(code, detail) from exc


def _run[T](call: Callable[[], T]) -> T:
    with _http_errors():
        return call()


# ---------------------------------------------------------------- Trends


@router.get("/current", response_model=CurrentTrend)
def get_current_trend(
    current_user: AppUser | None = Depends(get_optional_current_user),
    db: Session = Depends(get_db),
) -> CurrentTrend:
    """Trend da semana, a mesma para todos; é a apresentada no primeiro acesso.

    Aberta a visitantes (onboarding antes do cadastro): sem token, a resposta vem
    sem resposta própria e sem respostas de quem a pessoa segue.
    """
    return _run(lambda: trend_service.get_current_trend(db, current_user))


@router.get("/history", response_model=TrendHistory)
def list_trend_history(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TrendHistory:
    """Todas as Trends já publicadas, a da semana primeiro.

    Qualquer uma aceita resposta, não só a da semana.
    """
    return _run(lambda: trend_service.list_history(db, current_user))


@router.get("/{trend_id}", response_model=TrendDetail)
def get_trend(
    trend_id: UUID,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TrendDetail:
    """Página da Trend: definição, contagem, resposta própria e de quem você segue."""
    return _run(lambda: trend_service.get_trend_detail(db, trend_id, current_user))


@router.get("/{trend_id}/responses", response_model=TrendResponsePage)
def list_trend_responses(
    trend_id: UUID,
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    scope: Literal["following", "all"] = Query(default="all"),
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TrendResponsePage:
    return _run(
        lambda: trend_service.list_trend_responses(
            db,
            trend_id,
            current_user,
            cursor=cursor,
            limit=limit,
            following_only=scope == "following",
        )
    )


@router.post(
    "/{trend_id}/responses",
    response_model=TrendResponseRead,
    status_code=status.HTTP_201_CREATED,
)
def create_trend_response(
    trend_id: UUID,
    body: TrendResponseCreate,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    client: httpx.Client = Depends(get_deezer_client),
) -> TrendResponseRead:
    """Publica a resposta. Os itens são buscados no Deezer e copiados."""
    return _run(
        lambda: trend_service.create_response(db, trend_id, current_user, body, client)
    )


# ------------------------------------------------------------- Respostas


@responses_router.get("/{response_id}", response_model=TrendResponseRead)
def get_trend_response(
    response_id: UUID,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TrendResponseRead:
    return _run(lambda: trend_service.get_response(db, response_id, current_user))


@responses_router.delete("/{response_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_trend_response(
    response_id: UUID,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    _run(lambda: trend_service.delete_response(db, response_id, current_user))


@responses_router.post("/{response_id}/like", response_model=RecordaLikeState)
def like_trend_response(
    response_id: UUID,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecordaLikeState:
    return _run(lambda: trend_service.like(db, response_id, current_user))


@responses_router.delete("/{response_id}/like", response_model=RecordaLikeState)
def unlike_trend_response(
    response_id: UUID,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> RecordaLikeState:
    return _run(lambda: trend_service.unlike(db, response_id, current_user))


@responses_router.get("/{response_id}/comments", response_model=list[CommentRead])
def list_trend_response_comments(
    response_id: UUID,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> list[CommentRead]:
    return _run(lambda: trend_service.list_comments(db, response_id, current_user))


@responses_router.post(
    "/{response_id}/comments",
    response_model=CommentRead,
    status_code=status.HTTP_201_CREATED,
)
def create_trend_response_comment(
    response_id: UUID,
    body: CommentCreate,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CommentRead:
    return _run(
        lambda: trend_service.create_comment(
            db, response_id, current_user, body.content
        )
    )


@responses_router.delete(
    "/{response_id}/comments/{comment_id}", status_code=status.HTTP_204_NO_CONTENT
)
def delete_trend_response_comment(
    response_id: UUID,
    comment_id: UUID,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> None:
    _run(
        lambda: trend_service.delete_comment(db, response_id, comment_id, current_user)
    )


# ------------------------------------------------------------------ Perfil


@user_responses_router.get(
    "/{user_id}/trend-responses", response_model=TrendResponsePage
)
def list_user_trend_responses(
    user_id: UUID,
    cursor: str | None = Query(default=None),
    limit: int = Query(default=24, ge=1, le=60),
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TrendResponsePage:
    """Aba "Trends" do perfil, com a mesma privacidade da grade de recordas."""
    return _run(
        lambda: trend_service.list_user_responses(
            db, user_id, current_user, cursor=cursor, limit=limit
        )
    )


# -------------------------------------------------------------------- Feed


@timeline_router.get("/timeline", response_model=TimelinePage)
def get_timeline(
    scope: Literal["following", "general"] = Query(default="following"),
    cursor: str | None = Query(default=None),
    limit: int = Query(default=20, ge=1, le=50),
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TimelinePage:
    """Feed com recordas e respostas de Trends, no mesmo cursor.

    Com TRENDS_ENABLED desligado, devolve só recordas, já no formato novo.
    """
    return _run(
        lambda: timeline_service.get_timeline(
            db, current_user.user_id, scope=scope, cursor=cursor, limit=limit
        )
    )
