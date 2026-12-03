"""Notificações de Trends (include_trends), GET /feed/timeline e busca de álbuns."""

from datetime import timedelta

from app.core.time import now_utc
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
        }
    ]
    assert client.get(f"{API}/music/albums/search", params={"q": "  "}).json() == []
