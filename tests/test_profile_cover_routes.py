"""PUT /users/me/cover e /users/me/cover/photo; a capa no cabeçalho do perfil."""

import re

import pytest

from tests.factories import add_user, auth_headers

URL = "/api/v1/users/me/cover"
PHOTO_URL = "/api/v1/users/me/cover/photo"
PROFILE_URL = "/api/v1/users/me/profile?allow_incomplete=true"
JPEG = b"\xff\xd8\xff" + b"\x00" * 100
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100
COVERS = [f"https://cdn-images.dzcdn.net/images/cover/{n}/500x500.jpg" for n in "abcde"]


def _cover(client, user):
    return client.get(PROFILE_URL, headers=auth_headers(user)).json()["cover"]


def test_new_account_has_the_automatic_cover(client, common_user):
    assert _cover(client, common_user) == {
        "mode": "AUTO",
        "image_urls": [],
        "photo_url": None,
    }


def test_picks_up_to_four_music_images_in_order(client, common_user):
    picked = [COVERS[2], COVERS[0], COVERS[3]]
    resp = client.put(
        URL,
        json={"mode": "MUSIC", "image_urls": picked},
        headers=auth_headers(common_user),
    )

    assert resp.status_code == 200
    assert resp.json() == {"mode": "MUSIC", "image_urls": picked, "photo_url": None}
    assert _cover(client, common_user)["image_urls"] == picked


@pytest.mark.parametrize(
    "urls",
    [
        [],
        COVERS,  # cinco
        [COVERS[0], COVERS[0]],
        ["https://example.com/a.jpg"],
        ["http://cdn-images.dzcdn.net/images/cover/a/500x500.jpg"],
        ["https://dzcdn.net.evil.com/a.jpg"],
        ["javascript:alert(1)"],
    ],
)
def test_rejects_music_covers_outside_the_rules(client, common_user, urls):
    resp = client.put(
        URL,
        json={"mode": "MUSIC", "image_urls": urls},
        headers=auth_headers(common_user),
    )

    assert resp.status_code == 422
    assert _cover(client, common_user)["mode"] == "AUTO"


def test_photo_switches_to_photo_and_back_to_auto(client, common_user):
    headers = auth_headers(common_user)
    client.put(URL, json={"mode": "MUSIC", "image_urls": COVERS[:2]}, headers=headers)

    resp = client.put(
        PHOTO_URL,
        files={"file": ("cover", JPEG, "application/octet-stream")},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["mode"] == "PHOTO"
    assert body["image_urls"] == []
    assert re.fullmatch(
        r"/api/v1/recordas/media/cover-[0-9a-f-]{36}\.jpg", body["photo_url"]
    )
    assert client.get(body["photo_url"], headers=headers).status_code == 200

    resp = client.put(URL, json={"mode": "AUTO"}, headers=headers)
    assert resp.json() == {"mode": "AUTO", "image_urls": [], "photo_url": None}


def test_photo_rejects_what_is_not_an_image(client, common_user):
    resp = client.put(
        PHOTO_URL,
        files={"file": ("cover", MP4, "application/octet-stream")},
        headers=auth_headers(common_user),
    )

    assert resp.status_code == 415
    assert _cover(client, common_user)["mode"] == "AUTO"


def test_other_people_see_the_chosen_cover(client, db, common_user):
    client.put(
        URL,
        json={"mode": "MUSIC", "image_urls": COVERS[:1]},
        headers=auth_headers(common_user),
    )
    visitor = add_user(db, "visitante")

    resp = client.get(
        f"/api/v1/users/{common_user.user_id}/profile?allow_incomplete=true",
        headers=auth_headers(visitor),
    )
    assert resp.json()["cover"]["image_urls"] == COVERS[:1]


def test_requires_authentication(client):
    assert client.put(URL, json={"mode": "AUTO"}).status_code == 401
