"""Notification entity for in-app social events."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Uuid,
    false,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.time import now_utc
from app.db.session import Base

TYPE_FOLLOW_REQUEST = "FOLLOW_REQUEST"
TYPE_FOLLOW_ACCEPTED = "FOLLOW_ACCEPTED"
TYPE_NEW_FOLLOWER = "NEW_FOLLOWER"
TYPE_LIKE = "LIKE"
TYPE_COMMENT = "COMMENT"
TYPE_MENTION = "MENTION"
TYPE_CONTENT_REMOVED = "CONTENT_REMOVED"
TYPE_TREND_RESPONSE = "TREND_RESPONSE"
TYPE_TREND_LIKE = "TREND_LIKE"
TYPE_TREND_COMMENT = "TREND_COMMENT"

# Versões antigas do app não sabem exibir estes tipos: só aparecem com
# include_trends=true em GET /notifications.
TREND_NOTIFICATION_TYPES = (TYPE_TREND_RESPONSE, TYPE_TREND_LIKE, TYPE_TREND_COMMENT)

NOTIFICATION_TYPES = (
    TYPE_FOLLOW_REQUEST,
    TYPE_FOLLOW_ACCEPTED,
    TYPE_NEW_FOLLOWER,
    TYPE_LIKE,
    TYPE_COMMENT,
    TYPE_MENTION,
    TYPE_CONTENT_REMOVED,
    *TREND_NOTIFICATION_TYPES,
)

_TYPE_LIST = ", ".join(f"'{value}'" for value in NOTIFICATION_TYPES)


class Notification(Base):
    __tablename__ = "notification"
    __table_args__ = (
        CheckConstraint(f"type IN ({_TYPE_LIST})", name="ck_notification_type"),
        CheckConstraint(
            "recipient_id <> sender_id", name="ck_notification_no_self_notification"
        ),
        Index(
            "ix_notification_recipient_id_is_read_created_at",
            "recipient_id",
            "is_read",
            text("created_at DESC"),
        ),
        # Fila do push: só as que ainda não foram enviadas.
        Index(
            "ix_notification_unpushed",
            "created_at",
            postgresql_where=text("pushed_at IS NULL"),
            sqlite_where=text("pushed_at IS NULL"),
        ),
    )

    notification_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4
    )
    recipient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("app_user.user_id", ondelete="CASCADE"), nullable=False
    )
    sender_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("app_user.user_id", ondelete="SET NULL"), nullable=True
    )
    recorda_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("recorda.recorda_id", ondelete="SET NULL"), nullable=True
    )
    comment_id: Mapped[uuid.UUID | None] = mapped_column(Uuid, nullable=True)
    follow_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("follow.follow_id", ondelete="SET NULL"), nullable=True
    )
    trend_response_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid,
        ForeignKey("trend_response.response_id", ondelete="SET NULL"),
        nullable=True,
    )
    moderation_action_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("moderation_action.action_id"), nullable=True
    )
    type: Mapped[str] = mapped_column(String, nullable=False)
    is_read: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        default=now_utc,
        server_default=func.now(),
    )
    # Quando o push desta notificação foi reservado (ou nunca, se NULL). As antigas
    # nascem preenchidas pela migration, para não serem enviadas.
    pushed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
