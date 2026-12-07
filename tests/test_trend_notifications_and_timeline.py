"""Notificações de Trends (include_trends), GET /feed/timeline e busca de álbuns."""

from datetime import timedelta

import httpx

from app.core.http import get_deezer_client
from app.core.time import now_utc
from app.main import app
from app.models.app_user import STATUS_SUSPENDED
from app.models.notification import TYPE_LIKE, TYPE_TREND_LIKE
from tests.factories import (
    add_follow,
    add_notification,
    add_recorda,
    add_trend,
    add_trend_response,
    add_user,
    auth_headers,
)

API = "/api/v1"


# ----------------------------------------------------------- Notificações


def test_trend_notifications_are_hidden_from_old_apps(client, db, common_user):
    sender = add_user(db, "sender")
    trend = add_trend(db, title="Álbum no-skip", item_count=1)
    answer = add_trend_response(db, common_user, trend)
    recorda = add_recorda(db, common_user)
    add_notification(
        db, common_user, TYPE_LIKE, sender=sender, recorda_id=recorda.recorda_id
    )
    add_notification(
        db,
        common_user,
        TYPE_TREND_LIKE,
        sender=sender,
        trend_response_id=answer.response_id,
    )
    headers = auth_headers(common_user)

    old = client.get(f"{API}/notifications", headers=headers).json()
    assert [n["type"] for n in old["items"]] == [TYPE_LIKE]
    assert old["unread_count"] == 1

    new = client.get(
        f"{API}/notifications", params={"include_trends": True}, headers=headers
    ).json()
    assert {n["type"] for n in new["items"]} == {TYPE_LIKE, TYPE_TREND_LIKE}
    assert new["unread_count"] == 2
    trend_item = next(n for n in new["items"] if n["type"] == TYPE_TREND_LIKE)
    assert trend_item["trend_response_id"] == str(answer.response_id)
    assert trend_item["trend_title"] == "Álbum no-skip"
    assert trend_item["trend_image_url"] == "https://e.deezer.com/1.jpg"


def test_notifications_of_deleted_or_hidden_answers_disappear(client, db, common_user):
    sender = add_user(db, "sender")
    deleted = add_trend_response(db, common_user, add_trend(db))
    deleted.deleted_at = now_utc()
    db.commit()
    other_author = add_user(db, "other", status=STATUS_SUSPENDED)
    hidden = add_trend_response(db, other_author, add_trend(db, title="Outra"))
    for answer in (deleted, hidden):
        add_notification(
            db,
            common_user,
            TYPE_TREND_LIKE,
            sender=sender,
            trend_response_id=answer.response_id,
        )

    page = client.get(
        f"{API}/notifications",
        params={"include_trends": True},
        headers=auth_headers(common_user),
    ).json()

    assert page == {"items": [], "unread_count": 0}


# --------------------------------------------------------------- Timeline


def _timeline(client, user, **params):
    return client.get(
        f"{API}/feed/timeline", params=params, headers=auth_headers(user)
    ).json()


def test_timeline_mixes_both_kinds_in_order_across_pages(
    client, db, common_user, trends_on
):
    friend = add_user(db, "friend")
    add_follow(db, common_user, friend)
    base = now_utc()
    trend = add_trend(db)
    expected = []
    for i in range(5):
        if i % 2:
            answer = add_trend_response(
                db, friend, add_trend(db, title=f"T{i}"), created_at=base - timedelta(i)
            )
            expected.append(("TREND_RESPONSE", str(answer.response_id)))
        else:
            recorda = add_recorda(db, friend, created_at=base - timedelta(i))
            expected.append(("RECORDA", str(recorda.recorda_id)))
    add_trend_response(db, add_user(db, "stranger"), trend)

    seen, cursor = [], None
    while True:
        page = _timeline(
            client, common_user, limit=2, **({"cursor": cursor} if cursor else {})
        )
        for item in page["items"]:
            key = "recorda" if item["kind"] == "RECORDA" else "trend_response"
            id_field = "recorda_id" if key == "recorda" else "response_id"
            seen.append((item["kind"], item[key][id_field]))
        cursor = page["next_cursor"]
        if cursor is None:
            break

    assert seen == expected


def test_timeline_general_scope_includes_own_answers(
    client, db, common_user, trends_on
):
    answer = add_trend_response(db, common_user, add_trend(db))

    page = _timeline(client, common_user, scope="general")

    assert [i["trend_response"]["response_id"] for i in page["items"]] == [
        str(answer.response_id)
    ]


def test_timeline_only_has_recordas_while_trends_are_off(client, db, common_user):
    friend = add_user(db, "friend")
    add_follow(db, common_user, friend)
    recorda = add_recorda(db, friend)
    add_trend_response(db, friend, add_trend(db))

    page = _timeline(client, common_user)

    assert page["items"] == [
        {
            "kind": "RECORDA",
            "recorda": page["items"][0]["recorda"],
            "trend_response": None,
        }
    ]
    assert page["items"][0]["recorda"]["recorda_id"] == str(recorda.recorda_id)


def test_timeline_rejects_bad_cursor(client, common_user):
    response = client.get(
        f"{API}/feed/timeline",
        params={"cursor": "%%%"},
        headers=auth_headers(common_user),
    )

    assert response.status_code == 400


# ------------------------------------------------------------ Busca de álbum


def test_album_search_maps_deezer_results(client, deezer):
    deezer(
        {
            "/search/album": {
                "data": [
                    {
                        "id": 302127,
                        "title": "Discovery",
                        "cover_medium": "https://e.deezer.com/d.jpg",
                        "artist": {"name": "Daft Punk"},
                    },
                    {"id": 302127, "title": "Discovery"},
                    {"id": 0, "title": ""},
                ]
            }
        }
    )

    response = client.get(f"{API}/music/albums/search", params={"q": " discovery "})

    assert response.json() == [
        {
            "id": 302127,
            "title": "Discovery",
            "artist": "Daft Punk",
            "cover_url": "https://e.deezer.com/d.jpg",
            "record_type": None,
        }
    ]
    assert client.get(f"{API}/music/albums/search", params={"q": "  "}).json() == []


def _album(id_, title, artist, record_type="album"):
    return {
        "id": id_,
        "title": title,
        "artist": {"name": artist},
        "cover_medium": f"https://e.deezer.com/{id_}.jpg",
        "record_type": record_type,
    }


def _track(title, artist, album_id, album_title):
    return {
        "title": title,
        "artist": {"name": artist},
        "album": {
            "id": album_id,
            "title": album_title,
            "cover_medium": f"https://e.deezer.com/{album_id}.jpg",
        },
    }


def test_album_search_finds_the_album_of_a_song_and_drops_reissues(client, deezer):
    deezer(
        {
            "/search/album": {
                "data": [
                    _album(1, "As It Was", "Cover Band", "single"),
                    _album(2, "As It Was", "Harry Styles", "single"),
                    _album(3, "As It Was", "Harry Styles", "single"),
                    _album(4, "Greatest Hits", "Someone"),
                ]
            },
            "/search": {
                "data": [
                    _track("As It Was", "Harry Styles", 2, "As It Was"),
                    _track("As It Was", "Harry Styles", 9, "Harry's House"),
                    _track("Something else", "Nobody", 8, "Unrelated"),
                ]
            },
        }
    )

    body = client.get(f"{API}/music/albums/search", params={"q": "as it was"}).json()

    # The popular song's albums first, then Deezer's order; the same title by the
    # same artist once; a song that doesn't match brings nothing.
    assert [(a["id"], a["title"]) for a in body] == [
        (2, "As It Was"),
        (9, "Harry's House"),
        (1, "As It Was"),
        (4, "Greatest Hits"),
    ]
    assert body[1]["artist"] == "Harry Styles"
    assert body[0]["record_type"] == "single"


def test_album_search_pages_with_offset(client):
    seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append((request.url.path, dict(request.url.params)))
        if request.url.path == "/search":
            return httpx.Response(200, json={"data": []})
        return httpx.Response(200, json={"data": [_album(7, "Lover", "Taylor Swift")]})

    app.dependency_overrides[get_deezer_client] = lambda: httpx.Client(
        base_url="https://api.deezer.com", transport=httpx.MockTransport(handler)
    )

    first = client.get(f"{API}/music/albums/search", params={"q": "taylor"})
    later = client.get(
        f"{API}/music/albums/search", params={"q": "taylor", "offset": 50}
    )

    assert first.json()[0]["title"] == later.json()[0]["title"] == "Lover"
    album_calls = [params for path, params in seen if path == "/search/album"]
    assert album_calls == [
        {"q": "taylor", "index": "0", "limit": "50"},
        {"q": "taylor", "index": "50", "limit": "50"},
    ]
    # Song albums only on the first page.
    assert [path for path, _ in seen].count("/search") == 1
    too_far = client.get(f"{API}/music/albums/search", params={"q": "x", "offset": 300})
    assert too_far.status_code == 422


def test_album_search_answers_when_song_search_fails(client):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/search":
            return httpx.Response(500)
        return httpx.Response(200, json={"data": [_album(7, "Lover", "Taylor Swift")]})

    app.dependency_overrides[get_deezer_client] = lambda: httpx.Client(
        base_url="https://api.deezer.com", transport=httpx.MockTransport(handler)
    )

    response = client.get(f"{API}/music/albums/search", params={"q": "lover"})

    assert [a["id"] for a in response.json()] == [7]
