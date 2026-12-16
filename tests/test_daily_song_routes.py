"""Adivinha o som: jogo do dia, palpites, áudio, amigos e números."""

from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.core.http import get_audio_client
from app.main import app
from app.models import DailySongGame, DailySongPlay
from app.models.follow import STATUS_PENDING
from app.services import daily_song_service
from tests.factories import (
    add_follow,
    add_recorda,
    add_user,
    auth_headers,
    mp3_bytes,
)

API = "/api/v1/games/daily-song"
# 15h em UTC: meio-dia em São Paulo, dia 16/12/2026.
NOW = datetime(2026, 12, 16, 15, 0, tzinfo=UTC)
TODAY = date(2026, 12, 16)
FRAME_SECONDS = 1152 / 44100
# Prévia de 30 s, como as do Deezer, com tag ID3 e quadro Info.
PREVIEW = mp3_bytes(1150, id3=True, info_frame=True)


def _track(track_id, *, artist_id=27, title=None, artist=None, preview=True, **extra):
    return {
        "id": track_id,
        "title": title or f"Track {track_id}",
        "artist": {"id": artist_id, "name": artist or f"Artist {artist_id}"},
        "album": {
            "id": 1,
            "title": f"Album {track_id}",
            "cover_xl": f"https://e.deezer.com/{track_id}.jpg",
        },
        "preview": f"https://cdn.deezer.test/{track_id}.mp3" if preview else "",
        **extra,
    }


ANSWER = _track(111)
ROUTES = {
    "/chart/0/tracks": {"data": [{"id": 111, "preview": ANSWER["preview"]}]},
    "/track/111": ANSWER,
    "/track/222": _track(222),  # mesmo artista
    "/track/333": _track(333, artist_id=99),
    "/track/444": _track(444, artist_id=98),
    "/track/555": _track(555, artist_id=97),
    "/track/666": _track(666, artist_id=96),
    "/track/777": _track(777, artist_id=95),
}


@pytest.fixture
def clock(monkeypatch):
    """Relógio do jogo; `clock(datetime)` muda a hora."""
    current = {"now": NOW}
    monkeypatch.setattr(daily_song_service, "now_utc", lambda: current["now"])

    def _set(value: datetime) -> None:
        current["now"] = value

    return _set


@pytest.fixture
def audio(client):
    """CDN de prévias falso; guarda as URLs pedidas."""
    requested: list[str] = []
    files = {"/111.mp3": PREVIEW}

    def handler(request: httpx.Request) -> httpx.Response:
        requested.append(str(request.url))
        body = files.get(request.url.path)
        if body is None:
            return httpx.Response(404)
        return httpx.Response(200, content=body)

    app.dependency_overrides[get_audio_client] = lambda: httpx.Client(
        transport=httpx.MockTransport(handler)
    )
    yield files, requested
    app.dependency_overrides.pop(get_audio_client, None)


@pytest.fixture
def game(client, deezer, audio, clock):
    deezer(ROUTES)
    return client


def _today(client, user):
    return client.get(f"{API}/today", headers=auth_headers(user))


def _guess(client, user, track_id=None, **body):
    if track_id is not None:
        body["deezer_track_id"] = str(track_id)
    return client.post(f"{API}/today/guess", json=body, headers=auth_headers(user))


# ------------------------------------------------------------- Jogo do dia


def test_routes_require_authentication(client):
    for path in ("/today", "/today/audio", "/friends", "/me/stats"):
        assert client.get(f"{API}{path}").status_code == 401
    assert client.post(f"{API}/today/guess", json={"skip": True}).status_code == 401


def test_today_starts_playing_without_the_answer(game, db, common_user):
    response = _today(game, common_user)

    assert response.status_code == 200
    body = response.json()
    assert body["game_number"] == 1
    assert body["game_date"] == "2026-12-16"
    assert body["clip_seconds"] == [1, 2, 4, 7, 11, 16]
    assert body["status"] == "playing"
    assert body["attempts_used"] == 0
    assert body["unlocked_seconds"] == 1
    assert body["guesses"] == []
    assert body["answer"] is None
    # Meia-noite de 17/12 em São Paulo (UTC-3).
    assert body["next_game_at"].startswith("2026-12-17T03:00:00")
    assert "111" not in response.text and "cdn.deezer" not in response.text
    stored = db.scalar(select(DailySongGame))
    assert stored.title == "Track 111" and stored.deezer_artist_id == "27"
    assert stored.album_title == "Album 111"
    assert stored.cover_url == "https://e.deezer.com/111.jpg"
    # Só os primeiros 16 s ficam no banco.
    assert len(stored.audio_clip) == int(16 / FRAME_SECONDS) * 417


def test_game_is_created_once_per_day(game, db, common_user, audio):
    _, requested = audio
    other = add_user(db, "outra")

    assert _today(game, common_user).status_code == 200
    assert _today(game, other).status_code == 200
    assert _guess(game, other, skip=True).status_code == 200
    game.get(f"{API}/today/audio", headers=auth_headers(other))

    assert db.scalar(select(func.count()).select_from(DailySongGame)) == 1
    assert len(requested) == 1


def test_game_turns_at_sao_paulo_midnight(game, db, common_user, clock, deezer, audio):
    audio[0]["/888.mp3"] = mp3_bytes(50)
    first = _today(game, common_user).json()
    # 23h59 de 16/12 em São Paulo: ainda o mesmo jogo.
    clock(datetime(2026, 12, 17, 2, 59, tzinfo=UTC))
    assert _today(game, common_user).json()["game_date"] == first["game_date"]

    deezer(
        ROUTES
        | {
            "/chart/0/tracks": {
                "data": [
                    {"id": 111, "preview": "x"},
                    {"id": 888, "preview": "y"},
                ]
            },
            "/track/888": _track(888),
        }
    )
    clock(datetime(2026, 12, 17, 3, 0, tzinfo=UTC))
    second = _today(game, common_user).json()

    assert second["game_date"] == "2026-12-17"
    assert second["game_number"] == 2
    assert second["next_game_at"].startswith("2026-12-18T03:00:00")
    # A música de ontem não se repete.
    games = db.scalars(select(DailySongGame).order_by(DailySongGame.game_date)).all()
    assert [g.deezer_track_id for g in games] == ["111", "888"]


def test_audio_of_the_new_day_uses_the_fallback_candidate(
    game, db, common_user, audio, deezer
):
    files, _ = audio
    files["/333.mp3"] = mp3_bytes(100)
    # A primeira candidata sem prévia, a segunda com download quebrado: vale a outra.
    deezer(
        ROUTES
        | {
            "/chart/0/tracks": {
                "data": [
                    {"id": 444, "preview": "x"},
                    {"id": 555, "preview": "x"},
                    {"id": 333, "preview": "x"},
                ]
            },
            "/track/444": _track(444, preview=False),
            "/track/555": _track(555),
        }
    )

    assert _today(game, common_user).status_code == 200
    assert db.scalar(select(DailySongGame.deezer_track_id)) == "333"


def test_recorda_songs_are_candidates(game, db, common_user, audio, deezer):
    files, _ = audio
    files["/222.mp3"] = mp3_bytes(100)
    add_recorda(
        db, common_user, deezer_track_id="222", song_preview_url="https://p/222"
    )
    # Sem prévia salva, não entra.
    add_recorda(db, common_user, deezer_track_id="333", song_preview_url=None)
    deezer(ROUTES | {"/chart/0/tracks": {"data": []}})

    assert _today(game, common_user).status_code == 200
    assert db.scalar(select(DailySongGame.deezer_track_id)) == "222"


def test_no_candidate_answers_404(game, common_user, deezer):
    deezer(ROUTES | {"/chart/0/tracks": {"data": [{"id": 444, "preview": ""}]}})

    response = _today(game, common_user)

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Jogo do dia indisponível."
    audio = game.get(f"{API}/today/audio", headers=auth_headers(common_user))
    assert audio.status_code == 404
    assert _guess(game, common_user, skip=True).status_code == 404


def test_deezer_down_without_candidates_answers_404(game, common_user, deezer):
    deezer(error=httpx.ConnectError("offline"))

    assert _today(game, common_user).status_code == 404


def test_every_candidate_failing_answers_404(game, common_user, deezer):
    deezer({"/chart/0/tracks": ROUTES["/chart/0/tracks"], "/track/111": {"oops": 1}})

    assert _today(game, common_user).status_code == 404


def test_race_on_creation_keeps_the_first_game(
    game, db, common_user, monkeypatch, deezer, audio
):
    from app.repositories import daily_song_repository

    winner = _today(game, common_user).json()
    # O acesso atrasado escolhe outra música, porque a de hoje já conta como usada.
    files, _ = audio
    files["/888.mp3"] = mp3_bytes(50)
    chart = {"data": [{"id": 111, "preview": "x"}, {"id": 888, "preview": "x"}]}
    deezer(ROUTES | {"/chart/0/tracks": chart, "/track/888": _track(888)})
    # Simula outro acesso que não viu o jogo e tenta criar o mesmo dia.
    real = daily_song_repository.get_game_by_date
    calls = {"n": 0}

    def stale(session, game_date):
        calls["n"] += 1
        return None if calls["n"] == 1 else real(session, game_date)

    monkeypatch.setattr(daily_song_repository, "get_game_by_date", stale)
    other = add_user(db, "outra")

    body = _today(game, other).json()

    assert body["game_number"] == winner["game_number"]
    assert db.scalar(select(func.count()).select_from(DailySongGame)) == 1
    assert db.scalar(select(DailySongGame.deezer_track_id)) == "111"


# ------------------------------------------------------------------ Áudio


def _audio(client, user):
    return client.get(f"{API}/today/audio", headers=auth_headers(user))


def test_audio_grows_with_each_attempt(game, common_user):
    sizes = []
    for _ in range(3):
        response = _audio(game, common_user)
        assert response.status_code == 200
        assert response.headers["content-type"] == "audio/mpeg"
        assert response.headers["cache-control"] == "no-store"
        assert "location" not in response.headers
        assert b"cdn.deezer" not in response.content
        sizes.append(len(response.content))
        _guess(game, common_user, skip=True)

    assert sizes[0] == int(1 / FRAME_SECONDS) * 417
    assert sizes[0] < sizes[1] < sizes[2]
    assert sizes[2] == int(4 / FRAME_SECONDS) * 417


def test_audio_is_full_clip_once_finished(game, db, common_user):
    _guess(game, common_user, 111)
    stored = db.scalar(select(DailySongGame.audio_clip))

    assert _audio(game, common_user).content == stored


# ---------------------------------------------------------------- Palpites


def test_wrong_skip_artist_then_correct(game, common_user):
    wrong = _guess(game, common_user, 333).json()
    assert wrong["last_result"] == "wrong"
    assert wrong["status"] == "playing"
    assert wrong["answer"] is None
    assert wrong["unlocked_seconds"] == 2
    assert wrong["guesses"] == [
        {
            "result": "wrong",
            "track": {
                "deezer_track_id": "333",
                "title": "Track 333",
                "artist": "Artist 99",
            },
        }
    ]

    skipped = _guess(game, common_user, skip=True).json()
    assert skipped["last_result"] == "skip"
    assert skipped["guesses"][-1] == {"result": "skip", "track": None}
    assert skipped["unlocked_seconds"] == 4

    artist = _guess(game, common_user, 222).json()
    assert artist["last_result"] == "artist"
    assert artist["answer"] is None
    assert "Track 111" not in str(artist)

    won = _guess(game, common_user, 111).json()
    assert won["last_result"] == "correct"
    assert won["status"] == "won"
    assert won["attempts_used"] == 4
    assert won["unlocked_seconds"] == 16
    assert won["answer"] == {
        "deezer_track_id": "111",
        "title": "Track 111",
        "artist": "Artist 27",
        "album_title": "Album 111",
        "cover_url": "https://e.deezer.com/111.jpg",
    }
    assert [g["result"] for g in won["guesses"]] == [
        "wrong",
        "skip",
        "artist",
        "correct",
    ]
    # O estado depois mostra a mesma partida.
    today = _today(game, common_user).json()
    assert today["status"] == "won" and today["answer"]["title"] == "Track 111"


def test_other_release_of_the_same_song_is_correct(game, common_user, deezer):
    deezer(
        ROUTES
        | {
            "/track/999": _track(
                999, artist_id=5, title=" track 111 ", artist="ARTIST 27"
            )
        }
    )

    assert _guess(game, common_user, 999).json()["last_result"] == "correct"


def test_featured_artist_counts_as_artist(game, common_user, deezer):
    feat = _track(999, artist_id=5, contributors=[{"id": 5}, {"id": 27}, "x"])
    deezer(ROUTES | {"/track/999": feat})

    assert _guess(game, common_user, 999).json()["last_result"] == "artist"


def test_six_misses_lose_and_reveal_the_answer(game, common_user):
    for track_id in (333, 444, 555, 666, 777):
        body = _guess(game, common_user, track_id).json()
        assert body["status"] == "playing" and body["answer"] is None
    assert body["unlocked_seconds"] == 16

    lost = _guess(game, common_user, skip=True).json()

    assert lost["status"] == "lost"
    assert lost["attempts_used"] == 6
    assert lost["answer"]["deezer_track_id"] == "111"


def test_finished_game_answers_409(game, common_user):
    _guess(game, common_user, 111)

    response = _guess(game, common_user, skip=True)

    assert response.status_code == 409
    assert response.json()["error"]["message"] == "A partida de hoje já acabou."


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"skip": False},
        {"skip": True, "deezer_track_id": "111"},
        {"deezer_track_id": "abc"},
        {"deezer_track_id": ""},
        {"deezer_track_id": "111", "extra": 1},
    ],
)
def test_bad_bodies_answer_422(game, common_user, body):
    response = game.post(
        f"{API}/today/guess", json=body, headers=auth_headers(common_user)
    )

    assert response.status_code == 422


def test_unknown_and_repeated_tracks_answer_422(game, db, common_user):
    unknown = _guess(game, common_user, 4040)
    assert unknown.status_code == 422
    assert unknown.json()["error"]["message"] == "Música não encontrada."
    # Palpite inválido não gasta tentativa nem cria a partida.
    assert db.scalar(select(func.count()).select_from(DailySongPlay)) == 0

    assert _guess(game, common_user, 333).status_code == 200
    repeated = _guess(game, common_user, 333)

    assert repeated.status_code == 422
    assert repeated.json()["error"]["message"] == "Essa música já foi um palpite."
    assert _today(game, common_user).json()["attempts_used"] == 1


def test_deezer_down_on_guess_answers_502(game, common_user, deezer):
    _today(game, common_user)
    deezer(error=httpx.ConnectError("offline"))

    response = _guess(game, common_user, 333)

    assert response.status_code == 502
    assert response.json()["error"]["message"] == "Serviço de música indisponível"
    # O acerto não precisa do Deezer.
    assert _guess(game, common_user, 111).json()["status"] == "won"


def test_race_on_first_guess_reuses_the_play(game, db, common_user, monkeypatch):
    from app.repositories import daily_song_repository

    _guess(game, common_user, skip=True)
    real = daily_song_repository.get_play
    calls = {"n": 0}

    def stale(session, game_id, user_id, **kwargs):
        calls["n"] += 1
        return None if calls["n"] == 1 else real(session, game_id, user_id, **kwargs)

    monkeypatch.setattr(daily_song_repository, "get_play", stale)

    body = _guess(game, common_user, skip=True).json()

    assert body["attempts_used"] == 2
    assert db.scalar(select(func.count()).select_from(DailySongPlay)) == 1


# ------------------------------------------------------------------ Amigos


def test_friends_lists_only_followed_players_without_tracks(
    game, db, common_user, clock
):
    ana = add_user(db, "ana")
    bia = add_user(db, "bia")
    pending = add_user(db, "pendente")
    stranger = add_user(db, "estranho")
    idle = add_user(db, "parada")
    add_follow(db, common_user, ana)
    add_follow(db, common_user, bia)
    add_follow(db, common_user, idle)
    add_follow(db, common_user, pending, status=STATUS_PENDING)
    _guess(game, ana, 333)
    _guess(game, ana, 111)
    _guess(game, stranger, skip=True)
    _guess(game, pending, skip=True)
    _today(game, idle)
    clock(NOW + timedelta(minutes=5))
    _guess(game, bia, 222)

    response = game.get(f"{API}/friends", headers=auth_headers(common_user))

    assert response.status_code == 200
    items = response.json()["items"]
    assert [i["user"]["username"] for i in items] == ["bia", "ana"]
    assert items[0] == {
        "user": {
            "user_id": str(bia.user_id),
            "username": "bia",
            "profile_picture_url": None,
        },
        "status": "playing",
        "attempts_used": 1,
        "results": ["artist"],
    }
    assert items[1]["status"] == "won" and items[1]["results"] == ["wrong", "correct"]
    assert "Track" not in response.text and "deezer_track_id" not in response.text


def test_friends_is_empty_before_the_game_exists(client, clock, common_user):
    response = client.get(f"{API}/friends", headers=auth_headers(common_user))

    assert response.json() == {"items": []}


# ------------------------------------------------------------------ Números


def _past_game(db, days_ago: int, number: int) -> DailySongGame:
    game = DailySongGame(
        game_date=TODAY - timedelta(days=days_ago),
        game_number=number,
        deezer_track_id=str(9000 + number),
        title="Antiga",
        artist_name="Alguém",
        audio_clip=b"x",
    )
    db.add(game)
    db.commit()
    return game


def _play(db, user, game, status, attempts):
    db.add(
        DailySongPlay(
            game_id=game.game_id,
            user_id=user.user_id,
            status=status,
            attempts_used=attempts,
            guesses=[{"result": "skip"}] * attempts,
        )
    )
    db.commit()


def _stats(client, user):
    return client.get(f"{API}/me/stats", headers=auth_headers(user)).json()


def test_stats_without_plays(client, clock, common_user):
    assert _stats(client, common_user) == {
        "played": 0,
        "won": 0,
        "win_rate": 0,
        "current_streak": 0,
        "best_streak": 0,
        "distribution": [0, 0, 0, 0, 0, 0],
    }


def test_stats_count_streaks_across_days(game, db, common_user):
    # Dias 1..3: vitórias seguidas; dia 4: derrota; 5 e 6: vitórias; 7: abandonada.
    # Hoje: vitória em 2.
    plan = [
        (9, "won", 3),
        (8, "won", 1),
        (7, "won", 3),
        (6, "lost", 6),
        (5, "playing", 2),
        (2, "won", 6),
        (1, "won", 2),
    ]
    for number, (days_ago, status, attempts) in enumerate(plan, start=1):
        _play(db, common_user, _past_game(db, days_ago, number), status, attempts)
    _guess(game, common_user, skip=True)
    _guess(game, common_user, 111)

    stats = _stats(game, common_user)

    assert stats["played"] == 8
    assert stats["won"] == 6
    assert stats["win_rate"] == 75
    assert stats["current_streak"] == 3
    assert stats["best_streak"] == 3
    assert stats["distribution"] == [1, 2, 2, 0, 0, 1]


def test_current_streak_waits_for_today_and_breaks_on_a_loss(game, db, common_user):
    _play(db, common_user, _past_game(db, 1, 1), "won", 1)
    _play(db, common_user, _past_game(db, 2, 2), "won", 1)

    # Hoje ainda em jogo: a sequência de ontem continua valendo e não conta como jogo.
    _guess(game, common_user, skip=True)
    stats = _stats(game, common_user)
    assert stats["current_streak"] == 2
    assert stats["played"] == 2

    for track_id in (333, 444, 555, 666, 777):
        _guess(game, common_user, track_id)
    stats = _stats(game, common_user)
    assert stats["current_streak"] == 0
    assert stats["best_streak"] == 2
    assert stats["played"] == 3


def test_stats_are_per_user(game, db, common_user):
    other = add_user(db, "outra")
    _guess(game, other, 111)

    assert _stats(game, common_user)["played"] == 0
    assert _stats(game, other)["won"] == 1


# ------------------------------------------------------- Candidatas ruins


def test_bad_candidates_are_skipped(game, db, common_user, audio, deezer, monkeypatch):
    files, _ = audio
    files["/444.mp3"] = b"isto nao e um mp3"
    files["/555.mp3"] = mp3_bytes(800)
    # Nada além do limite é baixado: a prévia longa chega cortada.
    monkeypatch.setattr(daily_song_service, "MAX_PREVIEW_BYTES", 417 * 100)
    chart = {
        "data": [
            {"id": 333, "preview": "x"},
            {"id": 444, "preview": "x"},
            {"id": 555, "preview": "x"},
        ]
    }
    deezer(
        ROUTES
        | {
            "/chart/0/tracks": chart,
            "/track/333": {"id": 333, "title": "Sem artista", "artist": {}},
        }
    )
    monkeypatch.setattr(daily_song_service, "_seed_index", lambda _day, _size: 0)

    assert _today(game, common_user).status_code == 200

    stored = db.scalar(select(DailySongGame))
    assert stored.deezer_track_id == "555"
    assert len(stored.audio_clip) <= 417 * 100


def test_chart_with_unexpected_shape_is_ignored(game, common_user, deezer):
    deezer(ROUTES | {"/chart/0/tracks": {"data": {"id": 111}}})

    assert _today(game, common_user).status_code == 404


def test_audio_client_follows_redirects():
    generator = get_audio_client()
    audio_client = next(generator)

    assert audio_client.follow_redirects is True
    generator.close()
    assert audio_client.is_closed
