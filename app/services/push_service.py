"""Push pelo Expo: registro de aparelhos e envios agendados.

Envios agendados:
- tema do dia, a partir de DAILY_THEME_PUSH_HOUR;
- Trend da semana, na segunda-feira a partir de WEEKLY_TREND_PUSH_HOUR (ou no
  primeiro horário permitido depois disso, se o scheduler estava parado).

Nada sai depois de PUSH_QUIET_HOUR. Cada envio é registrado em `push_campaign`
antes de começar, então rodar o scheduler duas vezes não duplica avisos.

Notificações sociais (curtida, comentário, menção, seguidores, trends e moderação):
cada uma nova vira um push para os aparelhos de quem a recebe, no idioma da conta.
`notification.pushed_at` é reservado antes do envio, então também não duplicam.
"""

import logging
from dataclasses import dataclass
from datetime import datetime, timedelta

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.time import now_utc, to_local, week_start
from app.models import (
    AppUser,
    Notification,
    PushCampaign,
    PushDevice,
    Trend,
    TrendResponse,
)
from app.repositories._query import active_user_condition, insert_ignoring_conflicts
from app.services import recorda_theme_service, trend_service

logger = logging.getLogger(__name__)

EXPO_BATCH_SIZE = 100


@dataclass(frozen=True)
class PushMessage:
    title: str
    body: str
    data: dict


# ---------------------------------------------------------------- Aparelhos


def register_device(db: Session, user: AppUser, token: str, platform: str) -> None:
    """Associa o token ao usuário atual (o aparelho pode ter trocado de conta)."""
    device = db.get(PushDevice, token)
    if device is None:
        db.add(PushDevice(token=token, user_id=user.user_id, platform=platform))
    else:
        device.user_id = user.user_id
        device.platform = platform
        device.updated_at = now_utc()
    db.commit()


def unregister_device(db: Session, user: AppUser, token: str) -> None:
    db.execute(
        delete(PushDevice).where(
            PushDevice.token == token, PushDevice.user_id == user.user_id
        )
    )
    db.commit()


def active_tokens(db: Session) -> list[str]:
    stmt = (
        select(PushDevice.token)
        .join(AppUser, AppUser.user_id == PushDevice.user_id)
        .where(active_user_condition(AppUser))
        .order_by(PushDevice.token)
    )
    return list(db.scalars(stmt))


# -------------------------------------------------------------------- Envio


def send(
    db: Session, client: httpx.Client, tokens: list[str], message: PushMessage
) -> int:
    """Envia a mesma mensagem para vários aparelhos. Devolve quantos o Expo aceitou."""
    return send_many(db, client, [(token, message) for token in tokens])


def send_many(
    db: Session, client: httpx.Client, items: list[tuple[str, PushMessage]]
) -> int:
    """Envia em lotes de 100 e apaga os tokens que o Expo diz não existirem mais.

    Cada item é um aparelho e a mensagem dele. Devolve quantos avisos o Expo aceitou.
    """
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if settings.expo_access_token:
        headers["Authorization"] = f"Bearer {settings.expo_access_token}"

    accepted = 0
    dead: list[str] = []
    for start in range(0, len(items), EXPO_BATCH_SIZE):
        chunk = items[start : start + EXPO_BATCH_SIZE]
        batch = [token for token, _ in chunk]
        payload = [
            {
                "to": token,
                "title": message.title,
                "body": message.body,
                "data": message.data,
                "sound": "default",
            }
            for token, message in chunk
        ]
        try:
            response = client.post(
                settings.expo_push_url, json=payload, headers=headers
            )
            response.raise_for_status()
            tickets = response.json().get("data", [])
        except (httpx.HTTPError, ValueError):
            logger.exception("Falha ao enviar lote de push para o Expo")
            continue
        for token, ticket in zip(batch, tickets, strict=False):
            if ticket.get("status") == "ok":
                accepted += 1
            elif (ticket.get("details") or {}).get("error") == "DeviceNotRegistered":
                dead.append(token)
    if dead:
        db.execute(delete(PushDevice).where(PushDevice.token.in_(dead)))
        db.commit()
    return accepted


# --------------------------------------------------------------- Campanhas


def _claim(db: Session, key: str) -> bool:
    claimed = insert_ignoring_conflicts(
        db, PushCampaign, {"campaign_key": key}, ["campaign_key"]
    )
    db.commit()
    return claimed


def _finish(db: Session, key: str, recipients: int) -> None:
    db.execute(
        update(PushCampaign)
        .where(PushCampaign.campaign_key == key)
        .values(finished_at=now_utc(), recipients=recipients)
    )
    db.commit()


def _run_campaign(
    db: Session, client: httpx.Client, key: str, build_message
) -> int | None:
    if not _claim(db, key):
        return None
    try:
        message = build_message()
        accepted = send(db, client, active_tokens(db), message)
    except Exception:
        # A campanha fica marcada como iniciada: não reenviamos para não duplicar.
        logger.exception("Falha na campanha de push %s", key)
        return None
    _finish(db, key, accepted)
    logger.info("Campanha %s enviada para %s aparelhos", key, accepted)
    return accepted


def daily_theme_message(db: Session) -> PushMessage:
    theme = recorda_theme_service.today(db)
    return PushMessage(
        title="Tema do dia",
        body=f"Hoje o tema é: {theme.title}. Qual música combina com o seu dia?",
        data={
            "type": "DAILY_THEME",
            "day": theme.day.isoformat(),
            "theme_id": str(theme.theme_id),
        },
    )


def weekly_trend_message(db: Session) -> PushMessage:
    _, trend = trend_service.ensure_current_week(db)
    return PushMessage(
        title="Trend da semana",
        body=f"{trend.title}. Faça a sua!",
        data={"type": "WEEKLY_TREND", "trend_id": str(trend.trend_id)},
    )


def run_due_campaigns(
    db: Session, client: httpx.Client, now: datetime | None = None
) -> dict[str, int | None]:
    """Envia o que já está no horário e ainda não foi enviado. Devolve o que rodou."""
    local = to_local(now or now_utc())
    if local.hour >= settings.push_quiet_hour:
        return {}
    ran: dict[str, int | None] = {}

    if local.hour >= settings.daily_theme_push_hour:
        key = f"DAILY_THEME:{local.date().isoformat()}"
        ran[key] = _run_campaign(db, client, key, lambda: daily_theme_message(db))

    monday = week_start(local.date())
    is_due = local.date() > monday or local.hour >= settings.weekly_trend_push_hour
    if settings.trends_enabled and is_due:
        key = f"WEEKLY_TREND:{monday.isoformat()}"
        ran[key] = _run_campaign(db, client, key, lambda: weekly_trend_message(db))
    return {key: value for key, value in ran.items() if value is not None}


# ------------------------------------------------------ Notificações sociais

# Notificações mais velhas que isto não viram push (ex.: o scheduler ficou parado).
NOTIFICATION_PUSH_MAX_AGE = timedelta(minutes=30)
NOTIFICATION_PUSH_BATCH = 200

# Mesmos textos da lista de notificações do app, com o @ de quem fez a ação na frente.
_NOTIFICATION_TEXTS: dict[str, dict[str, str]] = {
    "pt-BR": {
        "FOLLOW_REQUEST": "@{user} quer seguir você",
        "FOLLOW_ACCEPTED": "@{user} aceitou seu pedido para seguir",
        "NEW_FOLLOWER": "@{user} começou a seguir você",
        "LIKE": "@{user} curtiu sua publicação",
        "COMMENT": "@{user} comentou em sua publicação",
        "MENTION": "@{user} marcou você em uma publicação",
        "TREND_RESPONSE": '@{user} fez a trend "{trend}" a partir do seu post',
        "TREND_LIKE": '@{user} curtiu seu post na trend "{trend}"',
        "TREND_COMMENT": '@{user} comentou no seu post na trend "{trend}"',
        "CONTENT_REMOVED": "Uma publicação sua foi removida pela moderação.",
    },
    "en": {
        "FOLLOW_REQUEST": "@{user} wants to follow you",
        "FOLLOW_ACCEPTED": "@{user} accepted your follow request",
        "NEW_FOLLOWER": "@{user} started following you",
        "LIKE": "@{user} liked your post",
        "COMMENT": "@{user} commented on your post",
        "MENTION": "@{user} mentioned you in a post",
        "TREND_RESPONSE": '@{user} joined the "{trend}" trend from your post',
        "TREND_LIKE": '@{user} liked your post in the "{trend}" trend',
        "TREND_COMMENT": '@{user} commented on your post in the "{trend}" trend',
        "CONTENT_REMOVED": "One of your posts was removed by moderation.",
    },
    "es": {
        "FOLLOW_REQUEST": "@{user} quiere seguirte",
        "FOLLOW_ACCEPTED": "@{user} aceptó tu solicitud para seguir",
        "NEW_FOLLOWER": "@{user} comenzó a seguirte",
        "LIKE": "A @{user} le gustó tu publicación",
        "COMMENT": "@{user} comentó en tu publicación",
        "MENTION": "@{user} te mencionó en una publicación",
        "TREND_RESPONSE": '@{user} hizo la trend "{trend}" a partir de tu post',
        "TREND_LIKE": 'A @{user} le gustó tu post en la trend "{trend}"',
        "TREND_COMMENT": '@{user} comentó tu post en la trend "{trend}"',
        "CONTENT_REMOVED": "Una publicación tuya fue eliminada por la moderación.",
    },
}


def notification_message(
    notification: Notification,
    language: str | None,
    sender_username: str | None,
    trend_title: str | None,
) -> PushMessage | None:
    """O push de uma notificação, ou None se faltar quem fez a ação."""
    texts = _NOTIFICATION_TEXTS.get(language or "", _NOTIFICATION_TEXTS["pt-BR"])
    template = texts.get(notification.type)
    if template is None:
        return None
    if "{user}" in template and not sender_username:
        return None
    body = template.format(user=sender_username or "", trend=trend_title or "")
    return PushMessage(
        title="Recorda",
        body=body,
        data={
            "type": "NOTIFICATION",
            "notification_id": str(notification.notification_id),
            "notification_type": notification.type,
        },
    )


def _claim_notifications(db: Session, now: datetime) -> list[Notification]:
    """Reserva as notificações ainda sem push (pushed_at = agora) e as devolve."""
    pending = list(
        db.scalars(
            select(Notification.notification_id)
            .where(Notification.pushed_at.is_(None))
            .order_by(Notification.created_at)
            .limit(NOTIFICATION_PUSH_BATCH)
        )
    )
    if not pending:
        return []
    claimed = list(
        db.scalars(
            update(Notification)
            .where(
                Notification.notification_id.in_(pending),
                Notification.pushed_at.is_(None),
            )
            .values(pushed_at=now)
            .returning(Notification.notification_id)
        )
    )
    db.commit()
    if not claimed:
        return []
    return list(
        db.scalars(
            select(Notification)
            .where(Notification.notification_id.in_(claimed))
            .order_by(Notification.created_at)
        )
    )


def send_pending_notifications(
    db: Session, client: httpx.Client, now: datetime | None = None
) -> int:
    """Manda o push das notificações novas. Devolve quantos avisos o Expo aceitou."""
    now = now or now_utc()
    notifications = _claim_notifications(db, now)
    cutoff = now - NOTIFICATION_PUSH_MAX_AGE
    fresh = [n for n in notifications if _aware(n.created_at) >= cutoff]
    if not fresh:
        return 0

    user_ids = {n.recipient_id for n in fresh} | {
        n.sender_id for n in fresh if n.sender_id
    }
    users = {
        user.user_id: user
        for user in db.scalars(select(AppUser).where(AppUser.user_id.in_(user_ids)))
    }
    tokens: dict = {}
    for device in db.scalars(
        select(PushDevice)
        .join(AppUser, AppUser.user_id == PushDevice.user_id)
        .where(
            PushDevice.user_id.in_({n.recipient_id for n in fresh}),
            active_user_condition(AppUser),
        )
        .order_by(PushDevice.token)
    ):
        tokens.setdefault(device.user_id, []).append(device.token)
    response_ids = {n.trend_response_id for n in fresh if n.trend_response_id}
    trend_titles = (
        dict(
            db.execute(
                select(TrendResponse.response_id, Trend.title)
                .join(Trend, Trend.trend_id == TrendResponse.trend_id)
                .where(TrendResponse.response_id.in_(response_ids))
            ).all()
        )
        if response_ids
        else {}
    )

    items: list[tuple[str, PushMessage]] = []
    for notification in fresh:
        recipient = users.get(notification.recipient_id)
        sender = users.get(notification.sender_id) if notification.sender_id else None
        message = notification_message(
            notification,
            recipient.language if recipient else None,
            sender.username if sender else None,
            trend_titles.get(notification.trend_response_id),
        )
        if message is None:
            continue
        items.extend(
            (token, message) for token in tokens.get(notification.recipient_id, [])
        )
    if not items:
        return 0
    return send_many(db, client, items)


def _aware(moment: datetime) -> datetime:
    """SQLite devolve datas sem fuso; o banco guarda sempre em UTC."""
    return moment if moment.tzinfo else moment.replace(tzinfo=now_utc().tzinfo)
