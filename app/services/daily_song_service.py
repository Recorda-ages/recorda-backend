"""Adivinha o som: uma música por dia, igual para todos, em até 6 tentativas.

O jogo do dia é criado no primeiro acesso depois da meia-noite de São Paulo. A
música sai das mais postadas em Recordas nos últimos 90 dias e do chart do Deezer,
sem repetir as do último ano, escolhida a partir da data (estável no dia). O jogo
guarda os dados da música e os primeiros 16 s da prévia em MP3, então as partidas
nunca pedem o áudio ao Deezer de novo. A resposta só aparece depois que a partida
acaba.
"""

import hashlib
import logging
from datetime import date, timedelta
from typing import Any

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.mp3 import cut_mp3
from app.core.time import local_midnight_utc, now_utc, to_local
from app.models import AppUser, DailySongGame, DailySongPlay
from app.models.daily_song import (
    RESULT_ARTIST,
    RESULT_CORRECT,
    RESULT_SKIP,
    RESULT_WRONG,
    STATUS_LOST,
    STATUS_PLAYING,
    STATUS_WON,
)
from app.repositories import daily_song_repository as repository
from app.schemas.daily_song import (
    Answer,
    DailySongStats,
    DailySongToday,
    FriendPlay,
    FriendPlayList,
    FriendUser,
    Guess,
    GuessCreate,
    GuessResponse,
    GuessTrack,
)
from app.services.music_service import MusicUnavailableError, normalize

logger = logging.getLogger(__name__)

CLIP_SECONDS = [1, 2, 4, 7, 11, 16]
MAX_ATTEMPTS = len(CLIP_SECONDS)
STORED_CLIP_SECONDS = CLIP_SECONDS[-1]

RECORDA_WINDOW_DAYS = 90
RECORDA_CANDIDATES = 50
CHART_CANDIDATES = 100
REPEAT_WINDOW_DAYS = 365
# Quantas músicas tentar (sem prévia, download falho) antes de desistir do dia.
MAX_CANDIDATE_TRIES = 5
# Uma prévia de 30 s a 320 kbps tem ~1,2 MB; nada além disso é baixado.
MAX_PREVIEW_BYTES = 2_000_000


class DailySongUnavailableError(Exception):
    """Nenhuma música pôde ser escolhida para o jogo de hoje."""


class GameFinishedError(Exception):
    """A partida de hoje já acabou."""


class InvalidGuessError(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def today() -> date:
    """Dia do jogo: muda à meia-noite de São Paulo."""
    return to_local(now_utc()).date()


# ------------------------------------------------------------ Jogo do dia


def _seed_index(game_date: date, size: int) -> int:
    digest = hashlib.sha256(f"daily-song:{game_date.isoformat()}".encode()).digest()
    return int.from_bytes(digest[:8], "big") % size


def _chart_track_ids(client: httpx.Client) -> list[str]:
    """Ids do chart do Deezer com prévia. Falhas não impedem o jogo."""
    try:
        response = client.get("/chart/0/tracks", params={"limit": CHART_CANDIDATES})
        response.raise_for_status()
        data = response.json().get("data", [])
    except (httpx.HTTPError, ValueError, AttributeError):
        logger.warning("Chart do Deezer indisponível para o Adivinha o som")
        return []
    if not isinstance(data, list):
        return []
    return [
        str(track["id"])
        for track in data
        if isinstance(track, dict) and track.get("id") and track.get("preview")
    ]


def _candidates(db: Session, client: httpx.Client, game_date: date) -> list[str]:
    since = now_utc() - timedelta(days=RECORDA_WINDOW_DAYS)
    used = repository.track_ids_used_since(
        db, game_date - timedelta(days=REPEAT_WINDOW_DAYS)
    )
    ordered = repository.most_posted_track_ids(db, since, RECORDA_CANDIDATES)
    ordered += _chart_track_ids(client)
    unique: list[str] = []
    for track_id in ordered:
        if track_id.isdecimal() and track_id not in used and track_id not in unique:
            unique.append(track_id)
    return unique


def _fetch_track(client: httpx.Client, track_id: str) -> dict[str, Any] | None:
    """A faixa do Deezer, ou None se ele não a conhece. Falha de rede sobe."""
    try:
        response = client.get(f"/track/{track_id}")
        response.raise_for_status()
        body = response.json()
    except (httpx.HTTPError, ValueError) as err:
        raise MusicUnavailableError from err
    # Ids desconhecidos voltam com status 200 e um corpo "error".
    if not isinstance(body, dict) or "error" in body or not body.get("id"):
        return None
    title = body.get("title")
    artist = body.get("artist") if isinstance(body.get("artist"), dict) else {}
    if not isinstance(title, str) or not title.strip() or not artist.get("name"):
        return None
    return body


def _download_preview(audio: httpx.Client, url: str) -> bytes:
    chunks: list[bytes] = []
    size = 0
    with audio.stream("GET", url) as response:
        response.raise_for_status()
        for chunk in response.iter_bytes():
            chunks.append(chunk)
            size += len(chunk)
            if size >= MAX_PREVIEW_BYTES:
                break
    return b"".join(chunks)[:MAX_PREVIEW_BYTES]


def _build_game(
    client: httpx.Client, audio: httpx.Client, track_id: str
) -> dict[str, Any] | None:
    """Dados e clipe de uma candidata, ou None se ela não serve."""
    try:
        track = _fetch_track(client, track_id)
        if track is None or not track.get("preview"):
            return None
        clip = cut_mp3(_download_preview(audio, track["preview"]), STORED_CLIP_SECONDS)
    except (MusicUnavailableError, httpx.HTTPError):
        logger.warning("Candidata %s do Adivinha o som indisponível", track_id)
        return None
    if not clip:
        return None
    artist = track["artist"]
    album = track.get("album") if isinstance(track.get("album"), dict) else {}
    cover = next(
        (
            album[key]
            for key in ("cover_xl", "cover_big", "cover_medium", "cover")
            if album.get(key)
        ),
        None,
    )
    return {
        "deezer_track_id": str(track["id"]),
        "title": track["title"].strip(),
        "artist_name": str(artist["name"]).strip(),
        "deezer_artist_id": str(artist["id"]) if artist.get("id") else None,
        "album_title": album.get("title") or None,
        "cover_url": cover,
        "audio_clip": clip,
    }


def ensure_today_game(
    db: Session, client: httpx.Client, audio: httpx.Client
) -> DailySongGame:
    """O jogo de hoje; cria no primeiro acesso do dia."""
    game_date = today()
    game = repository.get_game_by_date(db, game_date)
    if game is not None:
        return game

    candidates = _candidates(db, client, game_date)
    if not candidates:
        raise DailySongUnavailableError
    start = _seed_index(game_date, len(candidates))
    tries = min(MAX_CANDIDATE_TRIES, len(candidates))
    values = None
    for offset in range(tries):
        values = _build_game(
            client, audio, candidates[(start + offset) % len(candidates)]
        )
        if values is not None:
            break
    if values is None:
        raise DailySongUnavailableError

    game = DailySongGame(
        game_date=game_date, game_number=repository.next_game_number(db), **values
    )
    db.add(game)
    try:
        db.commit()
    except IntegrityError:
        # Outro acesso criou o jogo do dia ao mesmo tempo: vale o dele.
        db.rollback()
        game = repository.get_game_by_date(db, game_date)
        if game is None:  # pragma: no cover - conflito em outra restrição
            raise
    return game


# ---------------------------------------------------------------- Estado


def _unlocked_seconds(play: DailySongPlay | None) -> int:
    if play is None:
        return CLIP_SECONDS[0]
    if play.status != STATUS_PLAYING:
        return STORED_CLIP_SECONDS
    return CLIP_SECONDS[min(play.attempts_used, MAX_ATTEMPTS - 1)]


def _to_guess(raw: dict[str, Any]) -> Guess:
    track = None
    if raw.get("deezer_track_id"):
        track = GuessTrack(
            deezer_track_id=raw["deezer_track_id"],
            title=raw.get("title") or "",
            artist=raw.get("artist") or "",
        )
    return Guess(result=raw["result"], track=track)


def _state(game: DailySongGame, play: DailySongPlay | None) -> DailySongToday:
    status = play.status if play else STATUS_PLAYING
    answer = None
    if status != STATUS_PLAYING:
        answer = Answer(
            deezer_track_id=game.deezer_track_id,
            title=game.title,
            artist=game.artist_name,
            album_title=game.album_title,
            cover_url=game.cover_url,
        )
    return DailySongToday(
        game_number=game.game_number,
        game_date=game.game_date,
        clip_seconds=CLIP_SECONDS,
        status=status,
        attempts_used=play.attempts_used if play else 0,
        unlocked_seconds=_unlocked_seconds(play),
        guesses=[_to_guess(raw) for raw in (play.guesses if play else [])],
        answer=answer,
        next_game_at=local_midnight_utc(game.game_date + timedelta(days=1)),
    )


def get_today(
    db: Session, user: AppUser, client: httpx.Client, audio: httpx.Client
) -> DailySongToday:
    game = ensure_today_game(db, client, audio)
    return _state(game, repository.get_play(db, game.game_id, user.user_id))


def get_today_audio(
    db: Session, user: AppUser, client: httpx.Client, audio: httpx.Client
) -> bytes:
    """O clipe cortado até onde a pessoa já liberou."""
    game = ensure_today_game(db, client, audio)
    play = repository.get_play(db, game.game_id, user.user_id)
    return cut_mp3(game.audio_clip, _unlocked_seconds(play))


# ---------------------------------------------------------------- Palpite


def _get_or_create_play(db: Session, game: DailySongGame, user: AppUser):
    play = repository.get_play(db, game.game_id, user.user_id, for_update=True)
    if play is not None:
        return play
    play = DailySongPlay(
        game_id=game.game_id,
        user_id=user.user_id,
        status=STATUS_PLAYING,
        attempts_used=0,
        guesses=[],
    )
    db.add(play)
    try:
        db.flush()
    except IntegrityError:
        # Dois palpites simultâneos no primeiro acesso: segue com a linha que ficou.
        db.rollback()
        play = repository.get_play(db, game.game_id, user.user_id, for_update=True)
        if play is None:  # pragma: no cover - conflito em outra restrição
            raise
    return play


def _same_song(game: DailySongGame, title: str, artist: str) -> bool:
    """Outra edição da mesma música (single, álbum, remaster) também vale."""
    return normalize(title) == normalize(game.title) and normalize(artist) == normalize(
        game.artist_name
    )


def _judge(
    game: DailySongGame, client: httpx.Client, track_id: str
) -> tuple[str, dict[str, Any]]:
    if track_id == game.deezer_track_id:
        return RESULT_CORRECT, {
            "deezer_track_id": track_id,
            "title": game.title,
            "artist": game.artist_name,
        }
    track = _fetch_track(client, track_id)
    if track is None:
        raise InvalidGuessError("Música não encontrada.")
    artist = track["artist"]
    guessed = {
        "deezer_track_id": track_id,
        "title": track["title"].strip(),
        "artist": str(artist["name"]).strip(),
    }
    if _same_song(game, guessed["title"], guessed["artist"]):
        return RESULT_CORRECT, guessed
    artist_ids = {str(artist.get("id"))}
    contributors = track.get("contributors")
    if isinstance(contributors, list):
        artist_ids |= {str(c.get("id")) for c in contributors if isinstance(c, dict)}
    if game.deezer_artist_id and game.deezer_artist_id in artist_ids:
        return RESULT_ARTIST, guessed
    return RESULT_WRONG, guessed


def guess(
    db: Session,
    user: AppUser,
    body: GuessCreate,
    client: httpx.Client,
    audio: httpx.Client,
) -> GuessResponse:
    game = ensure_today_game(db, client, audio)
    play = _get_or_create_play(db, game, user)
    if play.status != STATUS_PLAYING:
        db.rollback()
        raise GameFinishedError

    if body.skip:
        result, entry = RESULT_SKIP, {}
    else:
        track_id = body.deezer_track_id
        if any(g.get("deezer_track_id") == track_id for g in play.guesses):
            db.rollback()
            raise InvalidGuessError("Essa música já foi um palpite.")
        try:
            result, entry = _judge(game, client, track_id)
        except (InvalidGuessError, MusicUnavailableError):
            db.rollback()
            raise

    now = now_utc()
    play.guesses = [*play.guesses, {"result": result, **entry}]
    play.attempts_used += 1
    play.updated_at = now
    if result == RESULT_CORRECT:
        play.status = STATUS_WON
    elif play.attempts_used >= MAX_ATTEMPTS:
        play.status = STATUS_LOST
    if play.status != STATUS_PLAYING:
        play.finished_at = now
    db.commit()
    state = _state(game, play)
    return GuessResponse(**state.model_dump(), last_result=result)


# ---------------------------------------------------------- Amigos e números


def list_friends(db: Session, user: AppUser) -> FriendPlayList:
    """Quem a pessoa segue e já jogou hoje, sem as músicas dos palpites."""
    game = repository.get_game_by_date(db, today())
    if game is None:
        return FriendPlayList(items=[])
    return FriendPlayList(
        items=[
            FriendPlay(
                user=FriendUser(
                    user_id=friend.user_id,
                    username=friend.username,
                    profile_picture_url=friend.profile_picture_url,
                ),
                status=play.status,
                attempts_used=play.attempts_used,
                results=[raw["result"] for raw in play.guesses],
            )
            for friend, play in repository.friend_plays(db, game.game_id, user.user_id)
        ]
    )


def get_stats(db: Session, user: AppUser) -> DailySongStats:
    """Partidas jogadas contam quando acabaram ou ficaram de um dia anterior.

    Sequências contam dias de calendário seguidos com vitória. A de hoje ainda em
    jogo (ou não começada) não quebra a sequência atual.
    """
    current_day = today()
    rows = repository.plays_with_dates(db, user.user_id)
    finished = [
        (game_date, play)
        for game_date, play in rows
        if play.status != STATUS_PLAYING or game_date < current_day
    ]
    won_dates = sorted(
        game_date for game_date, play in finished if play.status == STATUS_WON
    )
    distribution = [0] * MAX_ATTEMPTS
    for _, play in finished:
        if play.status == STATUS_WON and 1 <= play.attempts_used <= MAX_ATTEMPTS:
            distribution[play.attempts_used - 1] += 1

    best = run = 0
    previous: date | None = None
    for day in won_dates:
        run = run + 1 if previous == day - timedelta(days=1) else 1
        best = max(best, run)
        previous = day

    won_set = set(won_dates)
    today_status = next(
        (play.status for game_date, play in rows if game_date == current_day), None
    )
    current = 0
    if today_status != STATUS_LOST:
        day = current_day if today_status == STATUS_WON else current_day - timedelta(1)
        while day in won_set:
            current += 1
            day -= timedelta(days=1)

    played, won = len(finished), len(won_dates)
    return DailySongStats(
        played=played,
        won=won,
        win_rate=round(won * 100 / played) if played else 0,
        current_streak=current,
        best_streak=best,
        distribution=distribution,
    )
