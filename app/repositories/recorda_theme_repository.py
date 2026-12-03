"""Temas do dia: consulta e preenchimento sob demanda."""

from collections.abc import Collection
from datetime import date
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import RecordaTheme, RecordaThemeDay
from app.repositories._query import insert_ignoring_conflicts


def get_for_days(db: Session, days: Collection[date]) -> dict[date, RecordaTheme]:
    stmt = (
        select(RecordaThemeDay.day, RecordaTheme)
        .join(RecordaTheme, RecordaTheme.theme_id == RecordaThemeDay.theme_id)
        .where(RecordaThemeDay.day.in_(days))
    )
    return dict(db.execute(stmt).all())


def next_theme(db: Session) -> RecordaTheme | None:
    """Tema ativo usado há mais tempo; os nunca usados vêm primeiro, na ordem do cadastro."""
    last_used = (
        select(
            RecordaThemeDay.theme_id, func.max(RecordaThemeDay.day).label("last_day")
        )
        .group_by(RecordaThemeDay.theme_id)
        .subquery()
    )
    stmt = (
        select(RecordaTheme)
        .outerjoin(last_used, last_used.c.theme_id == RecordaTheme.theme_id)
        .where(RecordaTheme.deleted_at.is_(None))
        .order_by(
            last_used.c.last_day.asc().nulls_first(),
            RecordaTheme.created_at,
            RecordaTheme.theme_id,
        )
        .limit(1)
    )
    return db.scalars(stmt).first()


def assign(db: Session, day: date, theme_id: UUID) -> None:
    """Grava o tema do dia; se outra requisição gravou antes, mantém o dela."""
    insert_ignoring_conflicts(
        db, RecordaThemeDay, {"day": day, "theme_id": theme_id}, ["day"]
    )
    db.flush()
