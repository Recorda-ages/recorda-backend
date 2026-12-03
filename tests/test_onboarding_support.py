"""Suporte ao onboarding novo: Trend da semana sem conta, perfil sem música
favorita (só para o app novo) e disponibilidade do @."""

from datetime import timedelta

from app.core.time import now_utc
from app.models import TrendWeek, UserFavoriteArtist
from tests.factories import (
    add_follow,
    add_trend,
    add_trend_response,
    add_user,
    auth_headers,
    token_for,
)

API = "/api/v1"
INCOMPLETE = {"allow_incomplete": True}
SONG = {
    "fav_song_deezer_track_id": "3135556",
    "fav_song_title": "Harder, Better, Faster, Stronger",
    "fav_song_artist_name": "Daft Punk",
    "fav_song_cover_url": "https://e.deezer.com/c.jpg",
}


# ------------------------------------------------- Trend da semana sem conta


def test_visitor_sees_the_week_trend_without_personal_data(
    client, db, common_user, trends_on
):
    trend = add_trend(db, title="6 álbuns favoritos")
    friend = add_user(db, "friend")
    add_follow(db, common_user, friend)
    add_trend_response(db, friend, trend)

    visitor = client.get(f"{API}/trends/current")
    member = client.get(f"{API}/trends/current", headers=auth_headers(common_user))

    assert visitor.status_code == 200
    body = visitor.json()
    assert body["title"] == "6 álbuns favoritos"
    assert body["responses_count"] == 1
    assert body["my_response_id"] is None
    assert body["following_responses"] == []
    assert body["next_trend_at"]
    # Quem tem conta continua vendo as respostas de quem segue; a semana é a mesma.
    assert member.json()["trend_id"] == body["trend_id"]
    assert len(member.json()["following_responses"]) == 1
    assert db.query(TrendWeek).count() == 1


def test_visitor_with_an_expired_token_is_told_to_sign_in_again(
    client, db, common_user, trends_on
):
    add_trend(db)
    token = token_for(common_user, expires_delta=timedelta(-1))

    response = client.get(
        f"{API}/trends/current", headers={"Authorization": f"Bearer {token}"}
    )

    assert response.status_code == 401


def test_visitor_still_gets_404_while_trends_are_off(client, db):
    add_trend(db)

    assert client.get(f"{API}/trends/current").status_code == 404


# --------------------------------------------- Perfil sem música favorita


def test_old_apps_keep_the_409_for_an_account_without_a_favorite_song(
    client, common_user
):
    headers = auth_headers(common_user)

    assert client.get(f"{API}/users/me/profile", headers=headers).status_code == 409
    assert (
        client.get(f"{API}/users/me/music-preferences", headers=headers).status_code
        == 409
    )


def test_new_app_reads_its_own_profile_without_a_favorite_song(client, common_user):
    response = client.get(
        f"{API}/users/me/profile", params=INCOMPLETE, headers=auth_headers(common_user)
    )

    assert response.status_code == 200
    assert response.json()["favorite_song"] is None
    assert response.json()["username"] == common_user.username


def test_other_profiles_without_a_favorite_song(client, db, common_user):
    newcomer = add_user(db, "newcomer")
    viewer = auth_headers(common_user)
    path = f"{API}/users/{newcomer.user_id}/profile"

    # App antigo: a conta continua escondida como hoje (404), sem quebrar a tela.
    assert client.get(path, headers=viewer).status_code == 404
    new_app = client.get(path, params=INCOMPLETE, headers=viewer)
    assert new_app.status_code == 200
    assert new_app.json()["favorite_song"] is None


def test_profile_with_a_favorite_song_is_unchanged_by_the_flag(client, db):
    veteran = add_user(db, "veteran", **SONG)
    headers = auth_headers(veteran)

    plain = client.get(f"{API}/users/me/profile", headers=headers).json()
    flagged = client.get(
        f"{API}/users/me/profile", params=INCOMPLETE, headers=headers
    ).json()

    assert plain == flagged
    assert plain["favorite_song"]["title"] == SONG["fav_song_title"]


def test_music_preferences_without_a_favorite_song(client, db, common_user):
    db.add(
        UserFavoriteArtist(
            user_id=common_user.user_id, deezer_artist_id="27", artist_name="Daft Punk"
        )
    )
    db.commit()

    response = client.get(
        f"{API}/users/me/music-preferences",
        params=INCOMPLETE,
        headers=auth_headers(common_user),
    )

    assert response.status_code == 200
    body = response.json()
    assert body["favorite_track"] is None
    assert body["onboarding_completed"] is False
    assert [a["name"] for a in body["artists"]] == ["Daft Punk"]


# ---------------------------------------------------------- Disponibilidade do @


def test_username_availability_follows_the_register_rules(client, db):
    add_user(db, "maria.clara")
    gone = add_user(db, "ex.usuario")
    gone.deleted_at = now_utc()
    db.commit()

    def check(username):
        return client.get(
            f"{API}/auth/username-available", params={"username": username}
        )

    assert check("  Maria.Clara ").json() == {
        "username": "maria.clara",
        "available": False,
    }
    # O @ de uma conta apagada continua reservado, como no cadastro.
    assert check("ex.usuario").json()["available"] is False
    assert check("joao_99").json() == {"username": "joao_99", "available": True}


def test_username_availability_rejects_what_register_rejects(client):
    for bad in ("   ", "com espaco"):
        response = client.get(
            f"{API}/auth/username-available", params={"username": bad}
        )
        assert response.status_code == 422
    assert client.get(f"{API}/auth/username-available").status_code == 422


def test_register_and_availability_agree(client):
    client.post(
        f"{API}/auth/register",
        json={
            "name": "Ana",
            "username": "Ana.Souza",
            "email": "ana@example.com",
            "password": "12345678",
        },
    )

    response = client.get(
        f"{API}/auth/username-available", params={"username": "ana.souza"}
    )

    assert response.json()["available"] is False


# ------------------------------------- Conta nova sem o onboarding antigo


def test_account_without_old_onboarding_uses_the_app(client, db, trends_on):
    response = client.post(
        f"{API}/auth/register",
        json={
            "name": "Nova",
            "username": "nova",
            "email": "nova@example.com",
            "password": "12345678",
        },
    )
    assert response.status_code == 201
    assert response.json()["user"]["onboarding_completed"] is False
    headers = {"Authorization": f"Bearer {response.json()['access_token']}"}
    other = add_user(db, "other", **SONG)
    add_trend(db)

    for path in (
        "/feed/following",
        "/feed/general",
        "/feed/timeline",
        "/trends/current",
        "/notifications",
        f"/users/{other.user_id}/profile",
    ):
        assert client.get(f"{API}{path}", headers=headers).status_code == 200, path
    follow = client.post(f"{API}/users/{other.user_id}/follow", headers=headers)
    assert follow.status_code in (200, 201), follow.text
