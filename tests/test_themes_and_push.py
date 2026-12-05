"""Tema do dia, tema no recorda, registro de aparelhos e envios agendados de push."""

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.time import SAO_PAULO, local_today
from app.jobs import push_scheduler
from app.models import PushCampaign, PushDevice, RecordaTheme, RecordaThemeDay
from app.models.app_user import STATUS_SUSPENDED
from app.services import push_service
from tests.factories import (
    add_follow,
    add_notification,
    add_trend,
    add_trend_response,
    add_user,
    auth_headers,
)
from tests.test_recorda_routes import create_payload

API = "/api/v1"
TOKEN = "ExponentPushToken[abc123]"


def add_theme(db, title: str, **fields) -> RecordaTheme:
    theme = RecordaTheme(title=title, **fields)
    db.add(theme)
    db.commit()
    db.refresh(theme)
    return theme


# ------------------------------------------------------------- Tema do dia


def test_upcoming_days_cycle_through_themes_and_stay_fixed(client, db, common_user):
    saudade = add_theme(db, "Saudade", created_at=datetime(2026, 1, 1, tzinfo=UTC))
    amor = add_theme(db, "Amor", created_at=datetime(2026, 1, 2, tzinfo=UTC))
    add_theme(db, "Removido", deleted_at=datetime(2026, 1, 3, tzinfo=UTC))
    headers = auth_headers(common_user)

    first = client.get(
        f"{API}/themes/upcoming", params={"days": 3}, headers=headers
    ).json()
    again = client.get(f"{API}/themes/upcoming", headers=headers).json()
    today = client.get(f"{API}/themes/today", headers=headers).json()

    assert [d["title"] for d in first] == ["Saudade", "Amor", "Saudade"]
    assert first[0]["day"] == local_today().isoformat()
    assert [d["theme_id"] for d in again[:3]] == [
        str(saudade.theme_id),
        str(amor.theme_id),
        str(saudade.theme_id),
    ]
    assert len(again) == 7
    assert today == first[0]


def test_without_themes_today_is_404(client, common_user):
    headers = auth_headers(common_user)

    assert client.get(f"{API}/themes/today", headers=headers).status_code == 404
    assert client.get(f"{API}/themes/upcoming", headers=headers).status_code == 404


def test_themes_require_authentication(client):
    assert client.get(f"{API}/themes/today").status_code == 401


# ------------------------------------------------------- Tema no recorda


def test_recorda_keeps_todays_theme_and_shows_it(client, db, common_user):
    theme = add_theme(db, "Saudade")
    headers = auth_headers(common_user)
    client.get(f"{API}/themes/today", headers=headers)

    created = client.post(
        f"{API}/recordas",
        json=create_payload(theme_id=str(theme.theme_id)),
        headers=headers,
    )

    expected = {"theme_id": str(theme.theme_id), "title": "Saudade"}
    assert created.status_code == 201
    assert created.json()["theme"] == expected
    recorda_id = created.json()["recorda_id"]
    detail = client.get(f"{API}/recordas/{recorda_id}", headers=headers).json()
    assert detail["theme"] == expected

    friend = add_user(db, "friend")
    add_follow(db, friend, common_user)
    feed = client.get(f"{API}/feed/following", headers=auth_headers(friend)).json()
    assert feed["items"][0]["theme"] == expected


def test_recorda_without_theme_and_with_yesterdays_theme(client, db, common_user):
    theme = add_theme(db, "Amor")
    db.add(
        RecordaThemeDay(day=local_today() - timedelta(days=1), theme_id=theme.theme_id)
    )
    db.commit()
    headers = auth_headers(common_user)

    unchecked = client.post(f"{API}/recordas", json=create_payload(), headers=headers)
    late = client.post(
        f"{API}/recordas",
        json=create_payload(theme_id=str(theme.theme_id)),
        headers=headers,
    )

    assert unchecked.json()["theme"] is None
    assert late.status_code == 201


def test_recorda_rejects_a_theme_that_is_not_todays(client, db, common_user):
    other = add_theme(db, "Risada")

    response = client.post(
        f"{API}/recordas",
        json=create_payload(theme_id=str(other.theme_id)),
        headers=auth_headers(common_user),
    )

    assert response.status_code == 422
    assert response.json()["error"]["message"] == "Este tema não é o tema de hoje."


# ------------------------------------------------------------ Aparelhos


def test_register_moves_token_between_accounts_and_unregisters(client, db, common_user):
    other = add_user(db, "other")
    body = {"token": TOKEN, "platform": "ios"}

    assert (
        client.post(f"{API}/push-devices", json=body, headers=auth_headers(common_user))
    ).status_code == 204
    client.post(
        f"{API}/push-devices",
        json=body | {"platform": "android"},
        headers=auth_headers(other),
    )
    device = db.get(PushDevice, TOKEN)
    db.refresh(device)
    assert (device.user_id, device.platform) == (other.user_id, "android")

    client.delete(
        f"{API}/push-devices",
        params={"token": TOKEN},
        headers=auth_headers(common_user),
    )
    assert db.get(PushDevice, TOKEN) is not None
    client.delete(
        f"{API}/push-devices", params={"token": TOKEN}, headers=auth_headers(other)
    )
    db.expire_all()
    assert db.get(PushDevice, TOKEN) is None


def test_register_rejects_tokens_that_are_not_from_expo(client, common_user):
    response = client.post(
        f"{API}/push-devices",
        json={"token": "fcm:abc", "platform": "android"},
        headers=auth_headers(common_user),
    )

    assert response.status_code == 422


# ------------------------------------------------------------- Envios


class ExpoStub:
    """Imita o Expo: aceita tudo, menos os tokens marcados como desinstalados."""

    def __init__(self, dead=(), fail=False):
        self.dead, self.fail, self.requests = set(dead), fail, []

    def client(self) -> httpx.Client:
        def handler(request: httpx.Request) -> httpx.Response:
            if self.fail:
                return httpx.Response(500)
            messages = __import__("json").loads(request.content)
            self.requests.append(messages)
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"status": "error", "details": {"error": "DeviceNotRegistered"}}
                        if m["to"] in self.dead
                        else {"status": "ok", "id": "x"}
                        for m in messages
                    ]
                },
            )

        return httpx.Client(transport=httpx.MockTransport(handler))


def _local(hour: int, day_offset: int = 0) -> datetime:
    """Hoje (ou outro dia) às `hour` horas em São Paulo, a partir de uma segunda."""
    today = local_today()
    monday = today - timedelta(days=today.weekday())
    day = monday + timedelta(days=day_offset)
    return datetime(day.year, day.month, day.day, hour, tzinfo=SAO_PAULO)


def _devices(db, *users):
    for index, user in enumerate(users):
        db.add(
            PushDevice(
                token=f"ExponentPushToken[{index}]",
                user_id=user.user_id,
                platform="ios",
            )
        )
    db.commit()


def test_daily_and_weekly_pushes_go_once_and_drop_dead_tokens(
    db, trends_on, monkeypatch
):
    add_theme(db, "Saudade")
    trend = add_trend(db, title="6 álbuns favoritos")
    active, gone = add_user(db, "active"), add_user(db, "gone")
    suspended = add_user(db, "suspended", status=STATUS_SUSPENDED)
    _devices(db, active, gone, suspended)
    expo = ExpoStub(dead={"ExponentPushToken[1]"})
    monkeypatch.setattr(settings, "expo_access_token", "secret")

    with expo.client() as client:
        assert push_service.run_due_campaigns(db, client, _local(8)) == {}
        ran = push_service.run_due_campaigns(db, client, _local(10))
        again = push_service.run_due_campaigns(db, client, _local(15))

    monday = _local(10).date().isoformat()
    assert ran == {f"DAILY_THEME:{monday}": 1, f"WEEKLY_TREND:{monday}": 1}
    assert again == {}
    daily, weekly = expo.requests
    assert [m["to"] for m in daily] == ["ExponentPushToken[0]", "ExponentPushToken[1]"]
    assert daily[0]["body"].startswith("Hoje o tema é: Saudade.")
    assert daily[0]["data"]["type"] == "DAILY_THEME"
    assert weekly[0]["data"] == {
        "type": "WEEKLY_TREND",
        "trend_id": str(trend.trend_id),
    }
    assert db.scalars(select(PushDevice.token)).all() == [
        "ExponentPushToken[0]",
        "ExponentPushToken[2]",
    ]
    campaign = db.get(PushCampaign, f"DAILY_THEME:{monday}")
    assert campaign.recipients == 1 and campaign.finished_at is not None


def test_nothing_goes_out_at_night_and_weekly_catches_up_later_in_the_week(
    db, trends_on
):
    add_theme(db, "Amor")
    add_trend(db)
    _devices(db, add_user(db, "user"))
    expo = ExpoStub()

    with expo.client() as client:
        assert push_service.run_due_campaigns(db, client, _local(22)) == {}
        ran = push_service.run_due_campaigns(db, client, _local(9, day_offset=2))

    assert sorted(key.split(":")[0] for key in ran) == ["DAILY_THEME", "WEEKLY_TREND"]


def test_weekly_push_waits_for_trends_and_failures_are_not_resent(db):
    add_theme(db, "Calma")
    _devices(db, add_user(db, "user"))
    expo = ExpoStub(fail=True)

    with expo.client() as client:
        ran = push_service.run_due_campaigns(db, client, _local(10))
        again = push_service.run_due_campaigns(db, client, _local(11))

    key = f"DAILY_THEME:{_local(10).date().isoformat()}"
    assert ran == {key: 0}
    assert again == {}


def test_campaign_that_breaks_is_marked_and_skipped(db, trends_on):
    _devices(db, add_user(db, "user"))

    with ExpoStub().client() as client:
        ran = push_service.run_due_campaigns(db, client, _local(10))

    assert ran == {}
    keys = db.scalars(select(PushCampaign.campaign_key)).all()
    assert len(keys) == 2
    assert all(db.get(PushCampaign, key).finished_at is None for key in keys)


@pytest.mark.parametrize("enabled", [False, True])
def test_scheduler_tick_respects_the_switch(monkeypatch, enabled):
    calls = []
    monkeypatch.setattr(settings, "push_enabled", enabled)
    monkeypatch.setattr(
        push_service, "run_due_campaigns", lambda db, client: calls.append(1) or {}
    )
    monkeypatch.setattr(
        push_service, "send_pending_notifications", lambda db, client: 0
    )
    monkeypatch.setattr(push_scheduler, "SessionLocal", lambda: _NullSession())

    assert push_scheduler.tick() == {}
    assert calls == ([1] if enabled else [])


class _NullSession:
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


# ------------------------------------------------- Notificações sociais


def _notify(db, recipient, type_, sender=None, created_at=None, **fields):
    notification = add_notification(db, recipient, type_, sender=sender, **fields)
    if created_at is not None:
        notification.created_at = created_at
        db.commit()
    return notification


def test_new_notifications_go_out_once_in_the_recipient_language(db, trends_on):
    ana, bia = add_user(db, "ana"), add_user(db, "bia", language="en")
    joao = add_user(db, "joao")
    _devices(db, ana, bia)
    trend = add_trend(db, title="6 álbuns favoritos")
    post = add_trend_response(db, ana, trend)
    like = _notify(db, ana, "LIKE", sender=joao)
    _notify(db, bia, "NEW_FOLLOWER", sender=joao)
    _notify(db, ana, "TREND_COMMENT", sender=joao, trend_response_id=post.response_id)
    expo = ExpoStub()
    now = datetime.now(UTC)

    with expo.client() as client:
        sent = push_service.send_pending_notifications(db, client, now)
        again = push_service.send_pending_notifications(db, client, now)

    assert sent == 3 and again == 0
    [messages] = expo.requests
    by_token = {}
    for message in messages:
        by_token.setdefault(message["to"], []).append(message["body"])
    assert by_token["ExponentPushToken[0]"] == [
        "@joao curtiu sua publicação",
        '@joao comentou no seu post na trend "6 álbuns favoritos"',
    ]
    assert by_token["ExponentPushToken[1]"] == ["@joao started following you"]
    assert messages[0]["title"] == "Recorda"
    assert messages[0]["data"] == {
        "type": "NOTIFICATION",
        "notification_id": str(like.notification_id),
        "notification_type": "LIKE",
    }


def test_old_notifications_and_users_without_devices_get_no_push(db):
    ana, joao = add_user(db, "ana"), add_user(db, "joao")
    nodevice = add_user(db, "nodevice")
    _devices(db, ana)
    now = datetime.now(UTC)
    old = _notify(db, ana, "LIKE", sender=joao, created_at=now - timedelta(hours=2))
    _notify(db, nodevice, "LIKE", sender=joao)
    expo = ExpoStub()

    with expo.client() as client:
        assert push_service.send_pending_notifications(db, client, now) == 0

    assert expo.requests == []
    db.refresh(old)
    assert old.pushed_at is not None


def test_moderation_notice_needs_no_sender(db):
    ana = add_user(db, "ana", language="es")
    _devices(db, ana)
    _notify(db, ana, "CONTENT_REMOVED")
    expo = ExpoStub()

    with expo.client() as client:
        assert (
            push_service.send_pending_notifications(db, client, datetime.now(UTC)) == 1
        )

    assert expo.requests[0][0]["body"] == (
        "Una publicación tuya fue eliminada por la moderación."
    )


def test_scheduler_tick_sends_notifications_too(monkeypatch):
    monkeypatch.setattr(settings, "push_enabled", True)
    monkeypatch.setattr(push_service, "run_due_campaigns", lambda db, client: {})
    monkeypatch.setattr(
        push_service, "send_pending_notifications", lambda db, client: 2
    )
    monkeypatch.setattr(push_scheduler, "SessionLocal", lambda: _NullSession())

    assert push_scheduler.tick() == {"NOTIFICATIONS": 2}
