"""Trends: sorteio, página, respostas, perfil, curtidas e comentários."""

import uuid
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.core.time import local_midnight_utc, local_today, now_utc, week_start
from app.models import Notification, TrendResponse, TrendResponseItem, TrendWeek
from app.models.app_user import STATUS_SUSPENDED
from app.models.follow import STATUS_PENDING
from app.models.notification import (
    TYPE_TREND_COMMENT,
    TYPE_TREND_LIKE,
    TYPE_TREND_RESPONSE,
)
from tests.factories import (
    add_follow,
    add_trend,
    add_trend_response,
    add_user,
    auth_headers,
    deezer_album,
    deezer_artist,
    deezer_track,
)

API = "/api/v1"
ALBUMS = {f"/album/{i}": deezer_album(i) for i in (1, 2, 3)}


def _body(*ids, item_type="ALBUM", layout="LIST", **extra):
    return {
        "items": [{"item_type": item_type, "deezer_id": str(i)} for i in ids],
        "theme": "COVER",
        "layout": layout,
        **extra,
    }


# ------------------------------------------------------------ Kill switch


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("get", "/trends/current"),
        ("get", f"/trends/{uuid.uuid4()}"),
        ("get", f"/trend-responses/{uuid.uuid4()}"),
        ("get", f"/users/{uuid.uuid4()}/trend-responses"),
    ],
)
def test_routes_answer_404_while_trends_are_disabled(client, common_user, method, path):
    response = getattr(client, method)(
        f"{API}{path}", headers=auth_headers(common_user)
    )

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Trends indisponíveis."


def test_routes_require_authentication(client, trends_on):
    # Só a Trend da semana é aberta a visitantes (onboarding antes do cadastro).
    assert client.get(f"{API}/trends/{uuid.uuid4()}").status_code == 401
    assert client.get(f"{API}/feed/timeline").status_code == 401


# ------------------------------------------------------- Trend da semana


def test_current_trend_fills_the_week_with_the_next_queued_one(
    client, db, common_user, trends_on
):
    first = add_trend(db, released=False, title="Primeira da fila")
    add_trend(db, released=False, title="Segunda da fila")
    add_trend(
        db, released=False, title="Criada por usuário", creator_id=common_user.user_id
    )

    responses = [
        client.get(f"{API}/trends/current", headers=auth_headers(user)).json()
        for user in (common_user, add_user(db, "newcomer"))
    ]

    monday = week_start(local_today())
    assert [r["trend_id"] for r in responses] == [str(first.trend_id)] * 2
    assert responses[0]["week_start"] == monday.isoformat()
    assert responses[0]["my_response_id"] is None
    next_monday = local_midnight_utc(monday + timedelta(days=7))
    assert responses[0]["next_trend_at"].startswith(
        next_monday.strftime("%Y-%m-%dT%H:%M")
    )
    assert db.scalars(select(TrendWeek.trend_id)).all() == [first.trend_id]


def test_queue_reuses_the_oldest_trend_when_it_runs_out(
    client, db, common_user, trends_on
):
    monday = week_start(local_today())
    older = add_trend(db, week=monday - timedelta(days=14), title="Mais antiga")
    add_trend(db, week=monday - timedelta(days=7), title="Semana passada")

    response = client.get(f"{API}/trends/current", headers=auth_headers(common_user))

    assert response.json()["trend_id"] == str(older.trend_id)
    assert response.json()["week_start"] == (monday - timedelta(days=14)).isoformat()


def _current_id(client, user) -> str:
    return client.get(f"{API}/trends/current", headers=auth_headers(user)).json()[
        "trend_id"
    ]


def test_seasonal_trends_jump_the_queue_by_deadline(client, db, common_user, trends_on):
    monday = week_start(local_today())
    add_trend(db, released=False, title="Comum, cadastrada antes")
    add_trend(
        db, released=False, title="Sazonal tardia", queue_until=monday + timedelta(28)
    )
    # Na última semana em que vale, ainda entra, e na frente da que vale por mais tempo.
    last_call = add_trend(
        db, released=False, title="Sazonal no limite", queue_until=monday
    )

    assert _current_id(client, common_user) == str(last_call.trend_id)


def test_expired_seasonal_trends_are_never_drawn(client, db, common_user, trends_on):
    monday = week_start(local_today())
    add_trend(
        db, released=False, title="Venceu", queue_until=monday - timedelta(days=7)
    )
    regular = add_trend(db, released=False, title="Comum")

    assert _current_id(client, common_user) == str(regular.trend_id)


def test_expired_seasonal_trends_never_come_back_when_the_queue_recycles(
    client, db, common_user, trends_on
):
    monday = week_start(local_today())
    add_trend(
        db,
        title="Favoritos do ano passado",
        queue_until=monday - timedelta(days=14),
        week=monday - timedelta(days=21),
    )
    regular = add_trend(db, week=monday - timedelta(days=7), title="Comum")

    assert _current_id(client, common_user) == str(regular.trend_id)


def test_current_trend_without_trends_is_404(client, common_user, trends_on):
    response = client.get(f"{API}/trends/current", headers=auth_headers(common_user))

    assert response.status_code == 404
    assert response.json()["error"]["message"] == "Trend não encontrada."


def test_queued_trends_are_invisible_until_released(client, db, common_user, trends_on):
    add_trend(db)
    queued = add_trend(db, released=False, title="Na fila")
    headers = auth_headers(common_user)

    assert (
        client.get(f"{API}/trends/{queued.trend_id}", headers=headers).status_code
        == 404
    )
    response = client.post(
        f"{API}/trends/{queued.trend_id}/responses",
        json=_body(1, 2, 3),
        headers=headers,
    )
    assert response.status_code == 404


# ---------------------------------------------------------- Página da Trend


def test_trend_page_counts_and_shows_only_followed_answers(
    client, db, common_user, trends_on
):
    trend = add_trend(db)
    friend = add_user(db, "friend")
    stranger = add_user(db, "stranger")
    add_follow(db, common_user, friend)
    friend_answer = add_trend_response(db, friend, trend)
    add_trend_response(db, stranger, trend)
    mine = add_trend_response(db, common_user, trend)

    response = client.get(
        f"{API}/trends/{trend.trend_id}", headers=auth_headers(common_user)
    )

    body = response.json()
    assert response.status_code == 200
    assert body["title"] == trend.title
    assert body["responses_count"] == 3
    assert body["my_response_id"] == str(mine.response_id)
    assert [r["response_id"] for r in body["following_responses"]] == [
        str(friend_answer.response_id)
    ]
    assert body["following_responses"][0]["author"]["username"] == "friend"


def test_unknown_trend_is_404(client, common_user, trends_on):
    response = client.get(
        f"{API}/trends/{uuid.uuid4()}", headers=auth_headers(common_user)
    )

    assert response.status_code == 404


def test_trend_responses_paginate_and_respect_privacy(
    client, db, common_user, trends_on
):
    trend = add_trend(db)
    base = now_utc()
    public = [
        add_trend_response(
            db, add_user(db, f"public{i}"), trend, created_at=base - timedelta(i)
        )
        for i in range(3)
    ]
    private = add_user(db, "private", is_private=True)
    add_trend_response(db, private, trend)
    suspended = add_user(db, "suspended", status=STATUS_SUSPENDED)
    add_trend_response(db, suspended, trend)
    headers = auth_headers(common_user)

    first = client.get(
        f"{API}/trends/{trend.trend_id}/responses",
        params={"limit": 2},
        headers=headers,
    ).json()
    second = client.get(
        f"{API}/trends/{trend.trend_id}/responses",
        params={"limit": 2, "cursor": first["next_cursor"]},
        headers=headers,
    ).json()

    seen = [r["response_id"] for r in first["items"] + second["items"]]
    assert seen == [str(r.response_id) for r in public]
    assert second["next_cursor"] is None

    following = client.get(
        f"{API}/trends/{trend.trend_id}/responses",
        params={"scope": "following"},
        headers=headers,
    ).json()
    assert following["items"] == []


def test_invalid_cursor_is_400(client, db, common_user, trends_on):
    trend = add_trend(db)

    response = client.get(
        f"{API}/trends/{trend.trend_id}/responses",
        params={"cursor": "nope"},
        headers=auth_headers(common_user),
    )

    assert response.status_code == 400


# --------------------------------------------------------------- Postagem


def test_post_copies_items_from_deezer(client, db, common_user, trends_on, deezer):
    trend = add_trend(db)
    deezer(ALBUMS)

    response = client.post(
        f"{API}/trends/{trend.trend_id}/responses",
        json=_body(1, 2, 3),
        headers=auth_headers(common_user),
    )

    body = response.json()
    assert response.status_code == 201
    assert body["trend"]["trend_id"] == str(trend.trend_id)
    assert body["author"]["username"] == common_user.username
    assert body["theme"] == "COVER"
    assert body["layout"] == "LIST"
    assert body["items"][0] == {
        "position": 1,
        "item_type": "ALBUM",
        "deezer_id": "1",
        "title": "Album 1",
        "subtitle": "Artist 27 · 2001",
        "image_url": "https://e.deezer.com/album/1.jpg",
    }
    assert [i["position"] for i in body["items"]] == [1, 2, 3]
    assert body["via"] is None
    assert body["likes_count"] == body["comments_count"] == 0
    assert db.scalar(select(TrendResponseItem.title).limit(1)) is not None


def test_post_keeps_names_on_the_card_by_default(
    client, db, common_user, trends_on, deezer
):
    trend = add_trend(db)
    deezer(ALBUMS)

    response = client.post(
        f"{API}/trends/{trend.trend_id}/responses",
        json=_body(1, 2, 3),
        headers=auth_headers(common_user),
    )

    assert response.status_code == 201
    assert response.json()["show_names"] is True


def test_post_can_hide_names_on_the_card(client, db, common_user, trends_on, deezer):
    trend = add_trend(db)
    deezer(ALBUMS)

    created = client.post(
        f"{API}/trends/{trend.trend_id}/responses",
        json=_body(1, 2, 3, show_names=False),
        headers=auth_headers(common_user),
    )
    response_id = created.json()["response_id"]
    read = client.get(
        f"{API}/trend-responses/{response_id}", headers=auth_headers(common_user)
    )

    assert created.status_code == 201
    assert created.json()["show_names"] is False
    assert read.json()["show_names"] is False


def test_post_artist_and_track_snapshots(client, db, common_user, trends_on, deezer):
    trend = add_trend(db, item_type="MIXED", item_count=3)
    deezer(
        {
            "/artist/5": deezer_artist(5),
            "/album/1": deezer_album(1),
            "/track/9": deezer_track(9),
        }
    )
    body = {
        "items": [
            {"item_type": "ARTIST", "deezer_id": "5"},
            {"item_type": "ALBUM", "deezer_id": "1"},
            {"item_type": "TRACK", "deezer_id": "9"},
        ],
        "theme": "DARK",
        "layout": "LIST",
    }

    response = client.post(
        f"{API}/trends/{trend.trend_id}/responses",
        json=body,
        headers=auth_headers(common_user),
    )

    items = response.json()["items"]
    assert response.status_code == 201
    assert items[0]["title"] == "Artist 5"
    assert items[0]["subtitle"] is None
    assert items[0]["image_url"] == "https://e.deezer.com/artist/5.jpg"
    assert items[2]["subtitle"] == "Artist 27"
    assert items[2]["image_url"] == "https://e.deezer.com/track/9.jpg"


@pytest.mark.parametrize(
    ("body", "detail"),
    [
        (_body(1, 2), "Esta Trend pede exatamente 3 itens."),
        (_body(1, 2, 3, item_type="TRACK"), "Tipo de item diferente"),
        (_body(1, 1, 2), "O mesmo item foi escolhido mais de uma vez."),
        (_body(1, 2, 3, layout="GRID"), "Layout indisponível"),
        (_body(1, 2, 4), "Item 3 não encontrado no Deezer."),
    ],
)
def test_post_rejects_invalid_answers(
    client, db, common_user, trends_on, deezer, body, detail
):
    trend = add_trend(db)
    deezer(ALBUMS)

    response = client.post(
        f"{API}/trends/{trend.trend_id}/responses",
        json=body,
        headers=auth_headers(common_user),
    )

    assert response.status_code == 422
    assert response.json()["error"]["message"].startswith(detail)
    assert db.scalar(select(TrendResponse.response_id)) is None


def test_post_checks_the_trend_artist(client, db, common_user, trends_on, deezer):
    trend = add_trend(
        db,
        item_type="TRACK",
        item_count=1,
        scope_deezer_artist_id="99",
        scope_artist_name="Taylor Swift",
    )
    deezer({"/track/1": deezer_track(1, artist_id=27)})

    response = client.post(
        f"{API}/trends/{trend.trend_id}/responses",
        json=_body(1, item_type="TRACK", layout="HERO"),
        headers=auth_headers(common_user),
    )

    assert response.status_code == 422
    assert response.json()["error"]["message"] == "Item 1 não é de Taylor Swift."


def test_second_active_answer_is_409(client, db, common_user, trends_on, deezer):
    trend = add_trend(db)
    add_trend_response(db, common_user, trend)
    deezer(ALBUMS)

    response = client.post(
        f"{API}/trends/{trend.trend_id}/responses",
        json=_body(1, 2, 3),
        headers=auth_headers(common_user),
    )

    assert response.status_code == 409


def test_deezer_down_is_502_and_saves_nothing(
    client, db, common_user, trends_on, deezer
):
    trend = add_trend(db)
    deezer(error=httpx.ConnectError("offline"))

    response = client.post(
        f"{API}/trends/{trend.trend_id}/responses",
        json=_body(1, 2, 3),
        headers=auth_headers(common_user),
    )

    assert response.status_code == 502
    assert db.scalar(select(TrendResponse.response_id)) is None


def test_post_from_a_friend_answer_notifies_them(
    client, db, common_user, trends_on, deezer
):
    trend = add_trend(db)
    friend = add_user(db, "friend")
    origin = add_trend_response(db, friend, trend)
    deezer(ALBUMS)

    response = client.post(
        f"{API}/trends/{trend.trend_id}/responses",
        json=_body(1, 2, 3, via_response_id=str(origin.response_id)),
        headers=auth_headers(common_user),
    )

    assert response.status_code == 201
    assert response.json()["via"] == {
        "response_id": str(origin.response_id),
        "username": "friend",
    }
    notification = db.scalars(select(Notification)).one()
    assert notification.type == TYPE_TREND_RESPONSE
    assert notification.recipient_id == friend.user_id
    assert notification.trend_response_id == uuid.UUID(response.json()["response_id"])


@pytest.mark.parametrize("case", ["own", "other_trend", "private", "missing"])
def test_post_rejects_invalid_origin(client, db, common_user, trends_on, deezer, case):
    trend = add_trend(db)
    other_trend = add_trend(db, title="Outra")
    private = add_user(db, "private", is_private=True)
    origin = {
        "own": lambda: add_trend_response(db, common_user, trend),
        "other_trend": lambda: add_trend_response(
            db, add_user(db, "friend"), other_trend
        ),
        "private": lambda: add_trend_response(db, private, trend),
        "missing": lambda: None,
    }[case]()
    via_id = str(origin.response_id) if origin else str(uuid.uuid4())
    deezer(ALBUMS)

    response = client.post(
        f"{API}/trends/{trend.trend_id}/responses",
        json=_body(1, 2, 3, via_response_id=via_id),
        headers=auth_headers(common_user),
    )

    assert response.status_code == 422
    assert response.json()["error"]["message"] == "Resposta de origem inválida."


def test_post_to_unknown_trend_is_404(client, common_user, trends_on):
    response = client.post(
        f"{API}/trends/{uuid.uuid4()}/responses",
        json=_body(1, 2, 3),
        headers=auth_headers(common_user),
    )

    assert response.status_code == 404


# ------------------------------------------------------ Abrir e apagar


def test_get_response_respects_privacy(client, db, common_user, trends_on):
    trend = add_trend(db)
    private = add_user(db, "private", is_private=True)
    answer = add_trend_response(db, private, trend)
    path = f"{API}/trend-responses/{answer.response_id}"

    assert client.get(path, headers=auth_headers(common_user)).status_code == 403

    add_follow(db, common_user, private)
    response = client.get(path, headers=auth_headers(common_user))
    assert response.status_code == 200
    assert response.json()["response_id"] == str(answer.response_id)


def test_get_response_hides_suspended_authors(client, db, common_user, trends_on):
    author = add_user(db, "gone", status=STATUS_SUSPENDED)
    answer = add_trend_response(db, author, add_trend(db))

    response = client.get(
        f"{API}/trend-responses/{answer.response_id}",
        headers=auth_headers(common_user),
    )

    assert response.status_code == 404


def test_only_the_author_deletes_and_can_post_again(
    client, db, common_user, trends_on, deezer
):
    trend = add_trend(db)
    answer = add_trend_response(db, common_user, trend)
    other = add_user(db, "other")
    path = f"{API}/trend-responses/{answer.response_id}"

    assert client.delete(path, headers=auth_headers(other)).status_code == 403
    assert client.delete(path, headers=auth_headers(common_user)).status_code == 204
    assert client.get(path, headers=auth_headers(common_user)).status_code == 404
    assert client.delete(path, headers=auth_headers(common_user)).status_code == 404

    deezer(ALBUMS)
    repost = client.post(
        f"{API}/trends/{trend.trend_id}/responses",
        json=_body(1, 2, 3),
        headers=auth_headers(common_user),
    )
    assert repost.status_code == 201


# ------------------------------------------------------------------- Perfil


def test_profile_tab_lists_answers_with_profile_privacy(
    client, db, common_user, trends_on
):
    owner = add_user(db, "owner", is_private=True)
    first = add_trend_response(
        db, owner, add_trend(db), created_at=now_utc() - timedelta(days=1)
    )
    second = add_trend_response(db, owner, add_trend(db, title="Outra"))
    path = f"{API}/users/{owner.user_id}/trend-responses"

    assert client.get(path, headers=auth_headers(common_user)).status_code == 403

    add_follow(db, common_user, owner, status=STATUS_PENDING)
    assert client.get(path, headers=auth_headers(common_user)).status_code == 403

    own = client.get(path, headers=auth_headers(owner))
    assert [r["response_id"] for r in own.json()["items"]] == [
        str(second.response_id),
        str(first.response_id),
    ]

    missing = client.get(
        f"{API}/users/{uuid.uuid4()}/trend-responses",
        headers=auth_headers(common_user),
    )
    assert missing.status_code == 404


# ------------------------------------------------------- Curtir e comentar


def test_like_unlike_and_notify_once(client, db, common_user, trends_on):
    author = add_user(db, "author")
    answer = add_trend_response(db, author, add_trend(db))
    path = f"{API}/trend-responses/{answer.response_id}/like"
    headers = auth_headers(common_user)

    assert client.post(path, headers=headers).json() == {
        "likes_count": 1,
        "is_liked": True,
    }
    assert client.post(path, headers=headers).json()["likes_count"] == 1
    read = client.get(f"{API}/trend-responses/{answer.response_id}", headers=headers)
    assert read.json()["is_liked"] is True
    assert client.delete(path, headers=headers).json() == {
        "likes_count": 0,
        "is_liked": False,
    }

    notifications = db.scalars(select(Notification)).all()
    assert [n.type for n in notifications] == [TYPE_TREND_LIKE]

    client.post(path, headers=auth_headers(author))
    assert len(db.scalars(select(Notification)).all()) == 1


def test_comments_flow_and_permissions(client, db, common_user, trends_on):
    author = add_user(db, "author")
    answer = add_trend_response(db, author, add_trend(db))
    path = f"{API}/trend-responses/{answer.response_id}/comments"

    created = client.post(
        path, json={"content": "  boa escolha  "}, headers=auth_headers(common_user)
    )
    assert created.status_code == 201
    assert created.json()["content"] == "boa escolha"
    comment_id = created.json()["comment_id"]

    listed = client.get(path, headers=auth_headers(author)).json()
    assert [c["comment_id"] for c in listed] == [comment_id]
    read = client.get(
        f"{API}/trend-responses/{answer.response_id}",
        headers=auth_headers(author),
    )
    assert read.json()["comments_count"] == 1

    notification = db.scalars(select(Notification)).one()
    assert notification.type == TYPE_TREND_COMMENT
    assert str(notification.comment_id) == comment_id

    intruder = add_user(db, "intruder")
    assert (
        client.delete(f"{path}/{comment_id}", headers=auth_headers(intruder))
    ).status_code == 403
    assert (
        client.delete(f"{path}/{comment_id}", headers=auth_headers(author))
    ).status_code == 204
    assert db.scalars(select(Notification)).all() == []
    assert (
        client.delete(f"{path}/{comment_id}", headers=auth_headers(author))
    ).status_code == 404


def test_comment_author_can_delete_own_comment(client, db, common_user, trends_on):
    answer = add_trend_response(db, add_user(db, "author"), add_trend(db))
    path = f"{API}/trend-responses/{answer.response_id}/comments"
    comment_id = client.post(
        path, json={"content": "oi"}, headers=auth_headers(common_user)
    ).json()["comment_id"]

    response = client.delete(f"{path}/{comment_id}", headers=auth_headers(common_user))

    assert response.status_code == 204


def test_private_answers_cannot_be_liked_or_commented(
    client, db, common_user, trends_on
):
    private = add_user(db, "private", is_private=True)
    answer = add_trend_response(db, private, add_trend(db))
    base = f"{API}/trend-responses/{answer.response_id}"
    headers = auth_headers(common_user)

    assert client.post(f"{base}/like", headers=headers).status_code == 403
    assert client.delete(f"{base}/like", headers=headers).status_code == 403
    assert client.get(f"{base}/comments", headers=headers).status_code == 403
    assert (
        client.post(f"{base}/comments", json={"content": "x"}, headers=headers)
    ).status_code == 403


# ------------------------------------------------------------- Histórico


def test_history_lists_every_released_trend_current_first(
    client, db, common_user, trends_on
):
    monday = week_start(local_today())
    current = add_trend(db, title="Da semana")
    last_week = add_trend(db, title="Semana passada")
    rerun = add_trend(db, week=monday - timedelta(days=21), title="Rodou duas vezes")
    db.add(TrendWeek(week_start=monday - timedelta(days=35), trend_id=rerun.trend_id))
    db.commit()
    add_trend(db, released=False, title="Ainda na fila")
    removed = add_trend(db, title="Removida")
    removed.deleted_at = now_utc()
    db.commit()

    other = add_user(db, "other")
    mine = add_trend_response(db, common_user, last_week)
    add_trend_response(db, other, last_week)

    response = client.get(f"{API}/trends/history", headers=auth_headers(common_user))

    assert response.status_code == 200
    items = response.json()["items"]
    assert [i["title"] for i in items] == [
        "Da semana",
        "Semana passada",
        "Rodou duas vezes",
    ]
    assert [i["is_current"] for i in items] == [True, False, False]
    assert items[0]["trend_id"] == str(current.trend_id)
    assert items[1]["responses_count"] == 2
    assert items[1]["my_response_id"] == str(mine.response_id)
    assert items[1]["preview_images"] == ["https://e.deezer.com/1.jpg"] * 2
    assert items[2]["week_start"] == (monday - timedelta(days=35)).isoformat()
    assert items[2]["last_week_start"] == (monday - timedelta(days=21)).isoformat()
    assert items[2]["responses_count"] == 0
    assert items[2]["my_response_id"] is None
    assert items[2]["preview_images"] == []


def test_history_requires_authentication(client, trends_on):
    assert client.get(f"{API}/trends/history").status_code == 401


def test_a_past_trend_still_takes_responses(client, db, common_user, trends_on, deezer):
    add_trend(db, title="Da semana")
    past = add_trend(db, title="Semana passada")
    deezer(ALBUMS)

    response = client.post(
        f"{API}/trends/{past.trend_id}/responses",
        json=_body(1, 2, 3),
        headers=auth_headers(common_user),
    )

    assert response.status_code == 201
    assert response.json()["trend"]["trend_id"] == str(past.trend_id)
