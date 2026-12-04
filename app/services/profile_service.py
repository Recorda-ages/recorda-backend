"""Regra de privacidade e montagem do cabeçalho do perfil (contrato ProfileRead, C-2 do Épico 06)."""

from datetime import UTC, date, datetime, timedelta
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.music_preview import public_preview_url
from app.core.time import now_utc, to_local
from app.models import AppUser
from app.models.app_user import STATUS_ACTIVE
from app.models.follow import STATUS_ACCEPTED, STATUS_PENDING
from app.repositories import follow_repository, recorda_repository, user_repository
from app.schemas.profile import (
    ProfileCounts,
    ProfileFavoriteSong,
    ProfileMusicTastes,
    ProfileRead,
    ProfileRelationship,
    ProfileStreak,
)
from app.services import music_preference_service, profile_cover_service

FOLLOW_STATUS_MAP = {
    STATUS_ACCEPTED: "seguindo",
    STATUS_PENDING: "solicitado",
    None: "nenhuma",
}

# ---------------------------------------------------------------------------
# Erros de privacidade (reutilizados pela grade e outros serviços)
# ---------------------------------------------------------------------------


class UserNotFoundError(Exception):
    """Dono do perfil inexistente, excluído ou suspenso."""


class PrivateAccountError(Exception):
    """Conta privada e o visitante não é seguidor aceito."""


class IncompleteProfileError(Exception):
    """O usuário ainda não concluiu o onboarding musical."""


# ---------------------------------------------------------------------------
# Helpers de privacidade
# ---------------------------------------------------------------------------


def get_active_owner(db: Session, owner_id: UUID) -> AppUser:
    """Retorna o dono se existir e estiver ativo; levanta UserNotFoundError caso contrário."""
    owner = user_repository.get_by_id(db, owner_id)
    if owner is None or owner.status != STATUS_ACTIVE:
        raise UserNotFoundError
    return owner


def can_view_content(db: Session, owner: AppUser, viewer: AppUser) -> bool:
    """Dono, conta pública ou seguidor ACCEPTED podem ver o conteúdo. Retorna True ou False."""
    if owner.user_id == viewer.user_id or not owner.is_private:
        return True
    return follow_repository.is_accepted_follower(db, viewer.user_id, owner.user_id)


def authorize_content_access(db: Session, owner: AppUser, viewer: AppUser) -> None:
    """Levanta PrivateAccountError se viewer não tiver acesso ao perfil de owner."""
    if not can_view_content(db, owner, viewer):
        raise PrivateAccountError


def get_viewable_owner(db: Session, owner_id: UUID, viewer: AppUser) -> AppUser:
    """Dono ativo cujo conteúdo `viewer` pode ver.

    Levanta UserNotFoundError (inexistente, excluído ou suspenso) ou
    PrivateAccountError (conta privada sem seguidor aceito).
    """
    owner = get_active_owner(db, owner_id)
    authorize_content_access(db, owner, viewer)
    return owner


def get_music_tastes(
    db: Session, owner_id: UUID, viewer: AppUser
) -> ProfileMusicTastes:
    """Chips de artistas e gêneros do perfil, sob a mesma regra do conteúdo."""
    owner = get_viewable_owner(db, owner_id, viewer)
    return music_preference_service.read_profile_tastes(db, owner)


# ---------------------------------------------------------------------------
# Contadores do perfil
# ---------------------------------------------------------------------------


def count_recordas(db: Session, user_id: UUID) -> int:
    """Recordas vivas: exclusões pelo autor e pela moderação não contam."""
    return recorda_repository.count_by_user(db, user_id)


def count_followers(db: Session, user_id: UUID) -> int:
    return follow_repository.count_followers(db, user_id)


def count_following(db: Session, user_id: UUID) -> int:
    return follow_repository.count_following(db, user_id)


# ---------------------------------------------------------------------------
# Streak de publicações
# ---------------------------------------------------------------------------


def calculate_streak(days: set[date], today: date) -> ProfileStreak:
    """Dias seguidos com ao menos uma Recorda publicada, terminando hoje ou ontem.

    Hoje ainda não terminou: sem publicação hoje, a sequência de ontem segue valendo.
    """
    published_today = today in days
    day = today if published_today else today - timedelta(days=1)

    current_days = 0
    while day in days:
        current_days += 1
        day -= timedelta(days=1)

    return ProfileStreak(current_days=current_days, published_today=published_today)


def build_streak(db: Session, user_id: UUID) -> ProfileStreak:
    """Considera apenas os dias com Recordas vivas."""
    days = {
        _to_publication_day(created_at)
        for created_at in recorda_repository.list_publication_times(db, user_id)
    }
    return calculate_streak(days, to_local(now_utc()).date())


def _to_publication_day(value: datetime) -> date:
    """Dia de calendário em America/Sao_Paulo.

    O SQLite dos testes devolve datetime sem fuso; o valor gravado é UTC.
    """
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return to_local(value).date()


# ---------------------------------------------------------------------------
# Montagem do cabeçalho do perfil
# ---------------------------------------------------------------------------


def build_profile(
    db: Session, owner: AppUser, viewer: AppUser, *, allow_incomplete: bool = False
) -> ProfileRead:
    """Cabeçalho do perfil de `owner` visto por `viewer`.

    Identidade, música favorita e streak são sempre visíveis; os contadores
    só aparecem para quem pode ver o conteúdo (D-06). Sem música favorita, o
    perfil só é montado com `allow_incomplete` (app com o onboarding novo); os
    apps antigos esperam a música e continuam recebendo IncompleteProfileError.
    """

    can_view = can_view_content(db, owner, viewer)

    return ProfileRead(
        user_id=owner.user_id,
        name=owner.name,
        username=owner.username,
        profile_picture_url=owner.profile_picture_url,
        is_private=owner.is_private,
        counts=_build_counts(db, owner.user_id) if can_view else None,
        favorite_song=_build_favorite_song(owner, allow_incomplete=allow_incomplete),
        streak=build_streak(db, owner.user_id),
        relationship=_build_relationship(db, owner, viewer),
        can_view_content=can_view,
        cover=profile_cover_service.read(owner),
    )


def _build_relationship(
    db: Session, owner: AppUser, viewer: AppUser
) -> ProfileRelationship:
    """Relação do visitante com o dono: próprio perfil, seguindo, solicitado ou nenhuma."""

    if owner.user_id == viewer.user_id:
        return ProfileRelationship(
            is_self=True, follow_status="nenhuma", follow_id=None
        )

    follow = follow_repository.get_by_users(db, viewer.user_id, owner.user_id)
    return ProfileRelationship(
        is_self=False,
        follow_status=FOLLOW_STATUS_MAP[follow.status if follow else None],
        follow_id=follow.follow_id if follow else None,
    )


def _build_counts(db: Session, user_id: UUID) -> ProfileCounts:
    return ProfileCounts(
        recordas=count_recordas(db, user_id),
        followers=count_followers(db, user_id),
        following=count_following(db, user_id),
    )


def _build_favorite_song(
    user: AppUser, *, allow_incomplete: bool = False
) -> ProfileFavoriteSong | None:
    if (
        user.fav_song_deezer_track_id is None
        or user.fav_song_title is None
        or user.fav_song_artist_name is None
        or user.fav_song_cover_url is None
    ):
        if allow_incomplete:
            return None
        raise IncompleteProfileError
    return ProfileFavoriteSong(
        deezer_track_id=user.fav_song_deezer_track_id,
        title=user.fav_song_title,
        artist_name=user.fav_song_artist_name,
        cover_url=user.fav_song_cover_url,
        preview_url=public_preview_url(
            user.fav_song_deezer_track_id, user.fav_song_preview_url
        ),
    )
