import uuid
from datetime import datetime

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    DateTime,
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

ROLE_USER = "USER"
ROLE_ADMIN = "ADMIN"
STATUS_ACTIVE = "ACTIVE"
STATUS_SUSPENDED = "SUSPENDED"
DEFAULT_LANGUAGE = "pt-BR"


COVER_MODE_AUTO = "AUTO"
COVER_MODE_MUSIC = "MUSIC"
COVER_MODE_PHOTO = "PHOTO"


class AppUser(Base):
    __tablename__ = "app_user"
    __table_args__ = (
        CheckConstraint("role IN ('USER', 'ADMIN')", name="ck_app_user_role"),
        CheckConstraint("status IN ('ACTIVE', 'SUSPENDED')", name="ck_app_user_status"),
        CheckConstraint(
            "cover_mode IN ('AUTO', 'MUSIC', 'PHOTO')", name="ck_app_user_cover_mode"
        ),
        Index("uq_app_user_username_lower", func.lower(text("username")), unique=True),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid.uuid4
    )
    username: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    profile_picture_url: Mapped[str | None] = mapped_column(String, nullable=True)
    language: Mapped[str] = mapped_column(
        String,
        nullable=False,
        default=DEFAULT_LANGUAGE,
        server_default=DEFAULT_LANGUAGE,
    )
    is_private: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False, server_default=false()
    )
    role: Mapped[str] = mapped_column(
        String, nullable=False, default=ROLE_USER, server_default=ROLE_USER
    )
    status: Mapped[str] = mapped_column(
        String, nullable=False, default=STATUS_ACTIVE, server_default=STATUS_ACTIVE
    )
    fav_song_deezer_track_id: Mapped[str | None] = mapped_column(String, nullable=True)
    fav_song_title: Mapped[str | None] = mapped_column(String, nullable=True)
    fav_song_artist_name: Mapped[str | None] = mapped_column(String, nullable=True)
    fav_song_cover_url: Mapped[str | None] = mapped_column(String, nullable=True)
    fav_song_preview_url: Mapped[str | None] = mapped_column(String, nullable=True)
    # Capa do perfil. AUTO: o app monta com a música do perfil (padrão).
    # MUSIC: até 4 imagens escolhidas pela pessoa entre as suas músicas.
    # PHOTO: uma foto enviada pela pessoa.
    cover_mode: Mapped[str] = mapped_column(
        String, nullable=False, default=COVER_MODE_AUTO, server_default=COVER_MODE_AUTO
    )
    cover_image_urls: Mapped[list[str] | None] = mapped_column(JSON, nullable=True)
    cover_photo_url: Mapped[str | None] = mapped_column(String, nullable=True)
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
        onupdate=now_utc,
        server_default=func.now(),
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    @property
    def onboarding_completed(self) -> bool:
        return self.fav_song_deezer_track_id is not None
