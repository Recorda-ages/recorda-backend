"""Scheduler dos pushes: roda como serviço separado, com a mesma imagem da API.

    python -m app.jobs.push_scheduler

A cada 15 segundos manda o push das notificações novas e confere se há
campanha no horário. Seguro rodar mais de uma instância: cada envio é
reservado no banco antes de sair.
"""

import logging
import time

import httpx

from app.core.config import settings
from app.db.session import SessionLocal
from app.services import push_service

logger = logging.getLogger("push_scheduler")

INTERVAL_SECONDS = 15


def tick() -> dict[str, int | None]:
    if not settings.push_enabled:
        return {}
    with SessionLocal() as db, httpx.Client(timeout=15) as client:
        ran = push_service.run_due_campaigns(db, client)
        try:
            sent = push_service.send_pending_notifications(db, client)
        except Exception:
            db.rollback()
            logger.exception("Falha ao enviar o push das notificações")
        else:
            if sent:
                ran["NOTIFICATIONS"] = sent
        return ran


def main() -> None:  # pragma: no cover - laço infinito do processo
    logging.basicConfig(level=logging.INFO)
    logger.info("Push scheduler iniciado (PUSH_ENABLED=%s)", settings.push_enabled)
    while True:
        try:
            tick()
        except Exception:
            # Ex.: banco fora do ar ou migrations ainda rodando na API.
            logger.exception("Falha no ciclo do push scheduler")
        time.sleep(INTERVAL_SECONDS)


if __name__ == "__main__":  # pragma: no cover
    main()
