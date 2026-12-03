"""Push pelo Expo: registro de aparelhos e envios agendados.

Envios agendados:
- tema do dia, a partir de DAILY_THEME_PUSH_HOUR;
- Trend da semana, na segunda-feira a partir de WEEKLY_TREND_PUSH_HOUR (ou no
  primeiro horário permitido depois disso, se o scheduler estava parado).

Nada sai depois de PUSH_QUIET_HOUR. Cada envio é registrado em `push_campaign`
antes de começar, então rodar o scheduler duas vezes não duplica avisos.
"""

import logging
from dataclasses import dataclass
from datetime import datetime

import httpx
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.time import now_utc, to_local, week_start
from app.models import AppUser, PushCampaign, PushDevice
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
    """Envia em lotes de 100 e apaga os tokens que o Expo diz não existirem mais.

    Devolve quantos avisos o Expo aceitou.
    """
    headers = {"Accept": "application/json", "Content-Type": "application/json"}
    if settings.expo_access_token:
        headers["Authorization"] = f"Bearer {settings.expo_access_token}"

    accepted = 0
    dead: list[str] = []
    for start in range(0, len(tokens), EXPO_BATCH_SIZE):
        batch = tokens[start : start + EXPO_BATCH_SIZE]
        payload = [
            {
                "to": token,
                "title": message.title,
                "body": message.body,
                "data": message.data,
                "sound": "default",
            }
            for token in batch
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
