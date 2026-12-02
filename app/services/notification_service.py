from uuid import UUID

from sqlalchemy.engine import Row
from sqlalchemy.orm import Session

from app.models.app_user import STATUS_ACTIVE, AppUser
from app.models.follow import Follow
from app.models.moderation_action import ModerationAction
from app.models.notification import (
    TYPE_COMMENT,
    TYPE_CONTENT_REMOVED,
    TYPE_FOLLOW_ACCEPTED,
    TYPE_FOLLOW_REQUEST,
    TYPE_LIKE,
    TYPE_MENTION,
    TYPE_NEW_FOLLOWER,
    Notification,
)
from app.models.recorda import Recorda
from app.repositories import notification_repository as repository
from app.schemas.notification import (
    NotificationItem,
    NotificationPage,
    NotificationSender,
)


def list_notifications(
    db: Session,
    recipient_id: UUID,
    *,
    limit: int,
    offset: int,
    include_trends: bool = False,
) -> NotificationPage:
    rows = repository.list_for_recipient(
        db, recipient_id, limit=limit, offset=offset, include_trends=include_trends
    )

    return NotificationPage(
        items=[_to_item(row) for row in rows],
        unread_count=repository.count_unread(
            db, recipient_id, include_trends=include_trends
        ),
    )


def mark_all_as_read(db: Session, recipient_id: UUID) -> int:
    return repository.mark_all_as_read(db, recipient_id)


def notify_follow_request(db: Session, follow: Follow) -> Notification | None:
    """Conta privada: avisa o dono do perfil que há um pedido aguardando."""
    return _create(
        db,
        recipient_id=follow.following_id,
        sender_id=follow.follower_id,
        type_=TYPE_FOLLOW_REQUEST,
        follow_id=follow.follow_id,
    )


def notify_follow_accepted(db: Session, follow: Follow) -> Notification | None:
    """Avisa quem pediu sem commit; o aceite controla a transação."""
    return _create(
        db,
        recipient_id=follow.follower_id,
        sender_id=follow.following_id,
        type_=TYPE_FOLLOW_ACCEPTED,
        follow_id=follow.follow_id,
        commit=False,
    )


def notify_new_follower(db: Session, follow: Follow) -> Notification | None:
    """Conta pública: avisa o dono do perfil que ganhou um seguidor."""
    return _create(
        db,
        recipient_id=follow.following_id,
        sender_id=follow.follower_id,
        type_=TYPE_NEW_FOLLOWER,
        follow_id=follow.follow_id,
    )


def notify_like(db: Session, recorda: Recorda, sender_id: UUID) -> Notification | None:
    """Avisa o autor da Recorda que ela foi curtida."""
    return _create(
        db,
        recipient_id=recorda.user_id,
        sender_id=sender_id,
        type_=TYPE_LIKE,
        recorda_id=recorda.recorda_id,
    )


def notify_comment(
    db: Session, recorda: Recorda, sender_id: UUID, comment_id: UUID
) -> Notification | None:
    """Avisa o autor da Recorda que ela recebeu um comentário."""
    return _create(
        db,
        recipient_id=recorda.user_id,
        sender_id=sender_id,
        type_=TYPE_COMMENT,
        recorda_id=recorda.recorda_id,
        comment_id=comment_id,
    )


def notify_mention(
    db: Session, recorda: Recorda, recipient_id: UUID
) -> Notification | None:
    """Avisa quem foi marcado em uma Recorda."""
    return _create(
        db,
        recipient_id=recipient_id,
        sender_id=recorda.user_id,
        type_=TYPE_MENTION,
        recorda_id=recorda.recorda_id,
    )


def notify_content_removed(
    db: Session, author: AppUser, action: ModerationAction
) -> Notification | None:
    """Avisa o autor sem commit; a remoção administrativa controla a transação."""
    if author.deleted_at is not None or author.status != STATUS_ACTIVE:
        return None

    return _create(
        db,
        recipient_id=author.user_id,
        sender_id=None,
        type_=TYPE_CONTENT_REMOVED,
        moderation_action_id=action.action_id,
        commit=False,
    )


def _create(
    db: Session,
    *,
    recipient_id: UUID,
    sender_id: UUID | None,
    type_: str,
    recorda_id: UUID | None = None,
    comment_id: UUID | None = None,
    follow_id: UUID | None = None,
    moderation_action_id: UUID | None = None,
    commit: bool = True,
) -> Notification | None:
    if sender_id is not None and sender_id == recipient_id:
        return None

    return repository.add(
        db,
        Notification(
            recipient_id=recipient_id,
            sender_id=sender_id,
            type=type_,
            recorda_id=recorda_id,
            comment_id=comment_id,
            follow_id=follow_id,
            moderation_action_id=moderation_action_id,
        ),
        commit=commit,
    )


def _to_item(row: Row) -> NotificationItem:
    notification = row.Notification
    sender = None

    if notification.sender_id is not None:
        sender = NotificationSender(
            user_id=notification.sender_id,
            username=row.username,
            profile_picture_url=row.profile_picture_url,
        )

    is_content_removed = notification.type == TYPE_CONTENT_REMOVED
    shows_recorda = not is_content_removed and notification.recorda_id is not None
    removal_details = (row.removal_details or {}) if is_content_removed else {}

    return NotificationItem(
        notification_id=notification.notification_id,
        type=notification.type,
        is_read=notification.is_read,
        created_at=notification.created_at,
        sender=sender,
        recorda_id=notification.recorda_id,
        comment_id=notification.comment_id,
        follow_id=notification.follow_id,
        removal_reason=row.removal_reason if is_content_removed else None,
        recorda_song_title=(
            removal_details.get("song_title") or row.recorda_song_title
            if is_content_removed
            else None
        ),
        recorda_media_url=row.recorda_media_url if shows_recorda else None,
        recorda_media_type=row.recorda_media_type if shows_recorda else None,
        recorda_song_cover_url=row.recorda_song_cover_url if shows_recorda else None,
        trend_response_id=notification.trend_response_id,
        trend_title=getattr(row, "trend_title", None),
        trend_image_url=getattr(row, "trend_image_url", None),
    )
