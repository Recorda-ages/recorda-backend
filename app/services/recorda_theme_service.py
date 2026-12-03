"""Tema do dia: igual para todos e escolhido automaticamente.

Cada dia (horário de São Paulo) recebe o tema ativo usado há mais tempo, na
primeira vez em que alguém consulta aquele dia. Os temas se repetem em ciclo.
Para fixar o tema de uma data, basta inserir a linha em `recorda_theme_day`.
"""

from datetime import timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.time import local_today
from app.repositories import recorda_theme_repository as repository
from app.schemas.recorda_theme import DailyTheme

MAX_UPCOMING_DAYS = 14


class ThemeUnavailableError(Exception):
    """Nenhum tema ativo cadastrado."""


class InvalidRecordaThemeError(Exception):
    """O tema enviado não é o do dia."""


def upcoming(db: Session, days: int) -> list[DailyTheme]:
    """Hoje e os próximos dias, até `days` no total."""
    today = local_today()
    wanted = [today + timedelta(days=offset) for offset in range(days)]
    themes = repository.get_for_days(db, wanted)
    missing = [day for day in wanted if day not in themes]
    for day in missing:
        theme = repository.next_theme(db)
        if theme is None:
            raise ThemeUnavailableError
        repository.assign(db, day, theme.theme_id)
    if missing:
        db.commit()
        themes = repository.get_for_days(db, wanted)
    return [
        DailyTheme(day=day, theme_id=themes[day].theme_id, title=themes[day].title)
        for day in wanted
    ]


def today(db: Session) -> DailyTheme:
    return upcoming(db, 1)[0]


def validate_for_new_recorda(db: Session, theme_id: UUID | None) -> None:
    """Aceita o tema de hoje ou o de ontem (post começado antes da meia-noite)."""
    if theme_id is None:
        return
    current = local_today()
    themes = repository.get_for_days(db, [current, current - timedelta(days=1)])
    if theme_id not in {theme.theme_id for theme in themes.values()}:
        raise InvalidRecordaThemeError
