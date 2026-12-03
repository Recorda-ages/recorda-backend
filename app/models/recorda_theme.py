"""Tema do dia: uma palavra ou frase igual para todos, que inspira o recorda."""

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Index, String, Uuid, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import now_utc
from app.db.session import Base

TITLE_MAX_LENGTH = 60


class RecordaTheme(Base):
    __tablename__ = "recorda_theme"

    theme_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4
    )
    title: Mapped[str] = mapped_column(String(TITLE_MAX_LENGTH), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class RecordaThemeDay(Base):
    """Tema de cada dia (horário de São Paulo), preenchido sob demanda."""

    __tablename__ = "recorda_theme_day"
    __table_args__ = (Index("ix_recorda_theme_day_theme_id", "theme_id"),)

    day: Mapped[date] = mapped_column(Date, primary_key=True)
    theme_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("recorda_theme.theme_id"), nullable=False
    )
