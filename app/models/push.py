"""Aparelhos que recebem push e registro dos envios agendados."""

import uuid
from datetime import datetime

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import now_utc
from app.db.session import Base

PLATFORMS = ("ios", "android")


class PushDevice(Base):
    """Token do Expo Push de um aparelho; cada token pertence a um usuário por vez."""

    __tablename__ = "push_device"
    __table_args__ = (
        CheckConstraint(
            "platform IN ('ios', 'android')", name="ck_push_device_platform"
        ),
        Index("ix_push_device_user_id", "user_id"),
    )

    token: Mapped[str] = mapped_column(String(255), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("app_user.user_id", ondelete="CASCADE"), nullable=False
    )
    platform: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )


class PushCampaign(Base):
    """Um envio agendado (tema de um dia, trend de uma semana).

    A linha é gravada antes do envio: se dois schedulers rodarem ao mesmo
    tempo, só um consegue gravar e enviar.
    """

    __tablename__ = "push_campaign"

    campaign_key: Mapped[str] = mapped_column(String(80), primary_key=True)
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    recipients: Mapped[int | None] = mapped_column(Integer, nullable=True)
