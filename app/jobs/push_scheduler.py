"""Scheduler dos pushes: roda como serviço separado, com a mesma imagem da API.

    python -m app.jobs.push_scheduler

A cada minuto confere se há envio no horário. Seguro rodar mais de uma
instância: cada envio é reservado no banco antes de sair.
"""

import logging
import time

import httpx

from app.core.config import settings
from app.db.session import SessionLocal
from app.services import push_service

logger = logging.getLogger("push_scheduler")

INTERVAL_SECONDS = 60


def tick() -> dict[str, int | None]:
    if not settings.push_enabled:
        return {}
    with SessionLocal() as db, httpx.Client(timeout=15) as client:
        return push_service.run_due_campaigns(db, client)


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
