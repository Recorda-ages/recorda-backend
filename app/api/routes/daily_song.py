"""Adivinha o som: minijogo diário de descobrir a música pelo trecho."""

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.http import get_audio_client, get_deezer_client
from app.db.session import get_db
from app.models import AppUser
from app.schemas.daily_song import (
    DailySongStats,
    DailySongToday,
    FriendPlayList,
    GuessCreate,
    GuessResponse,
)
from app.services import daily_song_service as service
from app.services.music_service import MUSIC_UNAVAILABLE_MESSAGE, MusicUnavailableError

UNAVAILABLE_MESSAGE = "Jogo do dia indisponível."
FINISHED_MESSAGE = "A partida de hoje já acabou."

router = APIRouter(prefix="/games/daily-song", tags=["games"])


def _unavailable() -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, UNAVAILABLE_MESSAGE)


@router.get("/today", response_model=DailySongToday)
def get_today(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    client: httpx.Client = Depends(get_deezer_client),
    audio: httpx.Client = Depends(get_audio_client),
) -> DailySongToday:
    """O jogo de hoje para quem pergunta. A resposta só vem quando a partida acaba."""
    try:
        return service.get_today(db, current_user, client, audio)
    except service.DailySongUnavailableError as exc:
        raise _unavailable() from exc


@router.get(
    "/today/audio",
    response_class=Response,
    responses={200: {"content": {"audio/mpeg": {}}}},
)
def get_today_audio(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    client: httpx.Client = Depends(get_deezer_client),
    audio: httpx.Client = Depends(get_audio_client),
) -> Response:
    """O trecho liberado até agora, em MP3 cortado em quadros inteiros."""
    try:
        content = service.get_today_audio(db, current_user, client, audio)
    except service.DailySongUnavailableError as exc:
        raise _unavailable() from exc
    return Response(
        content=content,
        media_type="audio/mpeg",
        headers={"Cache-Control": "no-store"},
    )


@router.post("/today/guess", response_model=GuessResponse)
def post_guess(
    body: GuessCreate,
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
    client: httpx.Client = Depends(get_deezer_client),
    audio: httpx.Client = Depends(get_audio_client),
) -> GuessResponse:
    """Um palpite ou um pulo. Cada um gasta uma das 6 tentativas."""
    try:
        return service.guess(db, current_user, body, client, audio)
    except service.DailySongUnavailableError as exc:
        raise _unavailable() from exc
    except service.GameFinishedError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, FINISHED_MESSAGE) from exc
    except service.InvalidGuessError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, exc.message) from exc
    except MusicUnavailableError as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, MUSIC_UNAVAILABLE_MESSAGE
        ) from exc


@router.get("/friends", response_model=FriendPlayList)
def get_friends(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> FriendPlayList:
    """Quem a pessoa segue e já jogou hoje, só com as cores dos palpites."""
    return service.list_friends(db, current_user)


@router.get("/me/stats", response_model=DailySongStats)
def get_my_stats(
    current_user: AppUser = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> DailySongStats:
    return service.get_stats(db, current_user)
