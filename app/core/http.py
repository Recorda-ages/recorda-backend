"""Shared HTTP client provider for outbound API calls."""

from collections.abc import Generator

import httpx

from app.core.config import settings


def get_deezer_client() -> Generator[httpx.Client]:
    client = httpx.Client(
        base_url=settings.deezer_base_url,
        timeout=settings.deezer_timeout_seconds,
    )
    try:
        yield client
    finally:
        client.close()


def get_audio_client() -> Generator[httpx.Client]:
    """Cliente para baixar a prévia MP3 de uma música (links do CDN do Deezer)."""
    client = httpx.Client(
        timeout=settings.deezer_timeout_seconds, follow_redirects=True
    )
    try:
        yield client
    finally:
        client.close()
