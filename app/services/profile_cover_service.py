"""Capa do perfil: automática, imagens das músicas da pessoa ou uma foto própria."""

from urllib.parse import urlparse

from sqlalchemy.orm import Session

from app.models.app_user import (
    COVER_MODE_AUTO,
    COVER_MODE_MUSIC,
    COVER_MODE_PHOTO,
    AppUser,
)
from app.repositories import user_repository
from app.schemas.profile import COVER_MAX_IMAGES, ProfileCover, ProfileCoverUpdate
from app.services import media_service

# Capas e fotos de artista vêm do CDN do Deezer. Aceitar só esse domínio impede que a
# capa aponte para qualquer endereço da internet (imagem imprópria, rastreamento).
_ALLOWED_IMAGE_HOST_SUFFIX = ".dzcdn.net"
_MAX_URL_LENGTH = 500


class InvalidCoverError(Exception):
    """Capa MUSIC sem imagens, com imagens repetidas ou fora do CDN de músicas."""


def read(user: AppUser) -> ProfileCover:
    return ProfileCover(
        mode=user.cover_mode,
        image_urls=list(user.cover_image_urls or []),
        photo_url=user.cover_photo_url,
    )


def _is_music_image(url: str) -> bool:
    if len(url) > _MAX_URL_LENGTH:
        return False
    parsed = urlparse(url)
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "https" and host.endswith(_ALLOWED_IMAGE_HOST_SUFFIX)


def update(db: Session, user: AppUser, payload: ProfileCoverUpdate) -> ProfileCover:
    """AUTO limpa a escolha; MUSIC guarda de 1 a 4 imagens, na ordem enviada.

    A foto anterior deixa de ser usada; o arquivo fica, como no avatar.
    """
    if payload.mode == COVER_MODE_AUTO:
        user.cover_mode = COVER_MODE_AUTO
        user.cover_image_urls = None
        user.cover_photo_url = None
    else:
        urls = payload.image_urls
        if not 1 <= len(urls) <= COVER_MAX_IMAGES:
            raise InvalidCoverError()
        if len(set(urls)) != len(urls) or not all(map(_is_music_image, urls)):
            raise InvalidCoverError()
        user.cover_mode = COVER_MODE_MUSIC
        user.cover_image_urls = list(urls)
        user.cover_photo_url = None
    user_repository.save(db, user)
    return read(user)


def update_photo(db: Session, user: AppUser, content: bytes) -> ProfileCover:
    """Salva a foto (JPG, PNG ou WEBP, até 5 MB) e passa a capa para PHOTO."""
    user.cover_photo_url = media_service.upload_cover(db, content)
    user.cover_mode = COVER_MODE_PHOTO
    user.cover_image_urls = None
    user_repository.save(db, user)
    return read(user)
