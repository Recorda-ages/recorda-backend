"""GET /api/v1/rankings: quem mais publicou Recordas."""

from datetime import timedelta

from app.core.time import now_utc
from app.models.app_user import STATUS_SUSPENDED
from tests.factories import add_follow, add_recorda, add_user, auth_headers

URL = "/api/v1/rankings"


def _post(db, user, times=1, *, days_ago=0, **fields):
    for _ in range(times):
        add_recorda(db, user, created_at=now_utc() - timedelta(days=days_ago), **fields)


def _names(body):
    return [
        (entry["position"], entry["username"], entry["recordas_count"])
        for entry in body["entries"]
    ]


def test_friends_ranking_counts_this_week_with_my_position(client, db):
    me = add_user(db, "eu")
    ana = add_user(db, "ana")
    bia = add_user(db, "bia")
    stranger = add_user(db, "estranho")
    add_follow(db, me, ana)
    add_follow(db, me, bia)
    _post(db, ana, 3)
    _post(db, bia, 1)
    _post(db, me, 2)
    _post(db, stranger, 9)

    response = client.get(URL, headers=auth_headers(me))

    assert response.status_code == 200
    body = response.json()
    assert body["period"] == "week" and body["scope"] == "friends"
    assert _names(body) == [(1, "ana", 3), (2, "eu", 2), (3, "bia", 1)]
    assert body["me"]["position"] == 2
    assert body["me"]["recordas_count"] == 2


def test_all_scope_adds_public_accounts_but_not_unfollowed_private_ones(client, db):
    me = add_user(db, "eu")
    public = add_user(db, "publica")
    private = add_user(db, "privada", is_private=True)
    _post(db, public, 2)
    _post(db, private, 5)

    body = client.get(URL, params={"scope": "all"}, headers=auth_headers(me)).json()

    assert _names(body) == [(1, "publica", 2)]
    assert body["me"]["position"] is None
    assert body["me"]["recordas_count"] == 0
    assert body["me"]["username"] == "eu"


def test_ties_share_the_position(client, db):
    me = add_user(db, "eu")
    ana = add_user(db, "ana")
    add_follow(db, me, ana)
    _post(db, ana, 2)
    _post(db, me, 2)

    body = client.get(URL, headers=auth_headers(me)).json()

    assert _names(body) == [(1, "ana", 2), (1, "eu", 2)]


def test_leaves_out_deleted_recordas_and_suspended_accounts(client, db):
    me = add_user(db, "eu")
    ana = add_user(db, "ana")
    suspended = add_user(db, "suspensa", status=STATUS_SUSPENDED)
    add_follow(db, me, ana)
    add_follow(db, me, suspended)
    _post(db, ana, 1, deleted_at=now_utc())
    _post(db, suspended, 4)

    body = client.get(URL, headers=auth_headers(me)).json()

    assert body["entries"] == []


def test_week_ranking_ignores_older_posts_and_shows_the_change(client, db):
    me = add_user(db, "eu")
    ana = add_user(db, "ana")
    add_follow(db, me, ana)
    # Semana passada: ana 1ª, eu 2º. Esta semana: eu 1º, ana 2ª.
    _post(db, ana, 3, days_ago=7)
    _post(db, me, 1, days_ago=7)
    _post(db, me, 2)
    _post(db, ana, 1)

    body = client.get(URL, headers=auth_headers(me)).json()

    assert _names(body) == [(1, "eu", 2), (2, "ana", 1)]
    assert body["entries"][0]["position_change"] == 1
    assert body["entries"][1]["position_change"] == -1
    assert body["me"]["position_change"] == 1


def test_all_time_has_no_change_and_counts_everything(client, db):
    me = add_user(db, "eu")
    _post(db, me, 1, days_ago=400)
    _post(db, me, 1)

    body = client.get(URL, params={"period": "all"}, headers=auth_headers(me)).json()

    assert _names(body) == [(1, "eu", 2)]
    assert body["entries"][0]["position_change"] is None


def test_limit_keeps_my_position_outside_the_top(client, db):
    me = add_user(db, "eu")
    ana = add_user(db, "ana")
    add_follow(db, me, ana)
    _post(db, ana, 2)
    _post(db, me, 1)

    body = client.get(URL, params={"limit": 1}, headers=auth_headers(me)).json()

    assert _names(body) == [(1, "ana", 2)]
    assert body["me"]["position"] == 2


def test_requires_login_and_validates_params(client, db):
    me = add_user(db, "eu")
    assert client.get(URL).status_code == 401
    assert (
        client.get(URL, params={"period": "year"}, headers=auth_headers(me)).status_code
        == 422
    )
    assert (
        client.get(URL, params={"limit": 51}, headers=auth_headers(me)).status_code
        == 422
    )


def test_month_ranking_compares_with_last_month(client, db):
    me = add_user(db, "eu")
    _post(db, me, 1, days_ago=40)
    _post(db, me, 1)

    body = client.get(URL, params={"period": "month"}, headers=auth_headers(me)).json()

    assert _names(body) == [(1, "eu", 1)]
    # Sozinho nos dois meses: segue em 1º, sem variação.
    assert body["me"]["position_change"] in (0, None)
