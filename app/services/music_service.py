"""Business logic for music: proxies Deezer API and maps responses to schemas."""

import re
import time
import unicodedata
from dataclasses import dataclass
from typing import Any

import httpx
from fastapi import HTTPException

from app.schemas.music import AlbumRead, ArtistRead, GenreRead, TrackRead

MUSIC_UNAVAILABLE_MESSAGE = "Serviço de música indisponível"

ARTIST_SEARCH_FETCH_LIMIT = 50
ARTIST_SEARCH_RESULT_LIMIT = 25
ALBUM_SEARCH_PAGE_SIZE = 50
# Deezer stops paging a search at 300 results.
ALBUM_SEARCH_MAX_OFFSET = 300
# Song search behind album search: typing a song finds the album it is on. Only
# the most popular songs, or covers of them would crowd the albums.
ALBUM_SEARCH_TRACK_LIMIT = 5
ARTIST_POPULAR_LIMIT = 25
TRACK_POPULAR_LIMIT = 25
ALBUM_POPULAR_LIMIT = 25

# Deezer preview links expire ~15 minutes after being issued; cache for less than that.
PREVIEW_CACHE_SECONDS = 600
PREVIEW_CACHE_MAX_ENTRIES = 2000
_preview_cache: dict[str, tuple[float, str]] = {}

_NAME_EXACT = 0
_NAME_PREFIX = 1
_NAME_WORD = 2
_NAME_CONTAINS = 3
_NAME_OTHER = 4


def get_track_genre_name(client: httpx.Client, track_id: str) -> str | None:
    """Return the main genre name of a Deezer track, or None if unavailable.

    Deezer track objects carry no genre; it lives on the track's album.
    """
    if not track_id.isdecimal():
        return None
    try:
        track = _get_json(client, f"/track/{track_id}")
        album_info = track.get("album")
        album_id = album_info.get("id") if isinstance(album_info, dict) else None
        if not str(album_id).isdigit() or int(album_id) <= 0:
            return None
        album = _get_json(client, f"/album/{album_id}")
    except (httpx.HTTPError, ValueError):
        return None

    # ASVS 2.2.1: validate the external album/genre shape before storing it.
    genre_data = album.get("genres")
    genres = genre_data.get("data", []) if isinstance(genre_data, dict) else []
    genres = (
        [g for g in genres if isinstance(g, dict) and g.get("id") not in (0, -1, None)]
        if isinstance(genres, list)
        else []
    )
    main_genre = next(
        (g for g in genres if str(g.get("id")) == str(album.get("genre_id"))),
        genres[0] if genres else {},
    )
    name = main_genre.get("name")
    if isinstance(name, str) and name.strip():
        return name.strip()
    genre_id = album.get("genre_id")
    if str(genre_id).isdigit() and int(genre_id) > 0:
        try:
            name = _get_json(client, f"/genre/{int(genre_id)}").get("name")
        except (httpx.HTTPError, ValueError):
            return None
        return name.strip() if isinstance(name, str) and name.strip() else None
    return None


def get_genres(client: httpx.Client) -> list[GenreRead]:
    data = _get_data(client, "/genre")

    return [
        GenreRead(
            id=g["id"],
            name=g["name"],
            picture_url=g.get("picture_medium") or g.get("picture"),
        )
        for g in data
        if g.get("id") != 0
    ]


def search_artists(client: httpx.Client, q: str) -> list[ArtistRead]:
    data = _get_data(
        client, "/search/artist", params={"q": q, "limit": ARTIST_SEARCH_FETCH_LIMIT}
    )
    ranked = rank_artists(data, q)[:ARTIST_SEARCH_RESULT_LIMIT]
    return [
        ArtistRead(
            id=a["id"],
            name=a["name"],
            picture_url=a.get("picture_medium") or a.get("picture"),
        )
        for a in ranked
    ]


def search_albums(
    client: httpx.Client,
    q: str,
    *,
    offset: int = 0,
    limit: int = ALBUM_SEARCH_PAGE_SIZE,
) -> list[AlbumRead]:
    """Albums for `q`, one page of Deezer's album search at `offset`.

    Deezer's order (it weighs popularity) is kept inside each relevance tier: the
    title is the query, then every word of the query is in title and artist, then
    the rest. The first page also brings the albums of the most popular songs that
    match, ahead in their tier, so a song name finds its album. Re-releases with the
    same title and artist show once.
    """
    data = _get_data(
        client, "/search/album", params={"q": q, "index": offset, "limit": limit}
    )
    # A song's album that the album search also found keeps the fuller album object.
    found = {album.get("id"): album for album in data}
    candidates = [
        (found.get(album.get("id"), album), tier)
        for album, tier in (
            _albums_of_matching_tracks(client, q) if offset == 0 else []
        )
    ]
    candidates += [
        (album, _album_tier(album.get("title", ""), album, q)) for album in data
    ]
    candidates = [
        (album, tier)
        for album, tier in candidates
        if str(album.get("id") or "").isdigit()
        and int(album["id"]) > 0
        and album.get("title")
    ]
    unique = _unique_by(candidates, lambda pair: pair[0]["id"])
    unique = _unique_by(
        unique,
        lambda pair: (normalize(pair[0]["title"]), normalize(_album_artist(pair[0]))),
    )
    indexed = list(enumerate(unique))
    indexed.sort(key=lambda item: (item[1][1], item[0]))
    return [
        AlbumRead(
            id=album["id"],
            title=album["title"],
            artist=_album_artist(album),
            cover_url=album.get("cover_medium") or album.get("cover"),
            record_type=album.get("record_type"),
        )
        for _, (album, _tier) in indexed
    ]


def _album_artist(album: dict[str, Any]) -> str:
    artist = album.get("artist")
    return (artist.get("name") if isinstance(artist, dict) else None) or ""


def _album_tier(title: str, album: dict[str, Any], q: str) -> int:
    """0: the title is the query; 1: every word of the query is in title and artist."""
    query = normalize(q)
    if normalize(title) == query:
        return 0
    words = f"{normalize(title)} {normalize(_album_artist(album))}"
    return 1 if all(word in words for word in query.split()) else 2


def _albums_of_matching_tracks(
    client: httpx.Client, q: str
) -> list[tuple[dict[str, Any], int]]:
    """Albums of the most popular songs whose name and artist hold every word of `q`.

    Best effort: if the song search fails, the album search still answers.
    """
    try:
        tracks = _get_data(
            client, "/search", params={"q": q, "limit": ALBUM_SEARCH_TRACK_LIMIT}
        )
    except HTTPException:
        return []
    albums = []
    for track in tracks:
        album = track.get("album")
        if not isinstance(album, dict):
            continue
        if _album_tier(track.get("title", ""), track, q) > 1:
            continue
        # A song's album object has no artist: the song's artist made it.
        album = {**album, "artist": track.get("artist")}
        tier = min(
            _album_tier(track.get("title", ""), track, q),
            _album_tier(album.get("title", ""), album, q),
        )
        albums.append((album, tier))
    return albums


class MusicUnavailableError(Exception):
    """O Deezer não respondeu."""


class MusicItemNotFoundError(Exception):
    """O Deezer não conhece o item pedido."""


@dataclass(frozen=True)
class ItemSnapshot:
    """Cópia do item no momento da publicação, para o card não depender do Deezer."""

    title: str
    subtitle: str | None
    image_url: str
    artist_ids: frozenset[str]


_ITEM_PATHS = {"ALBUM": "/album", "ARTIST": "/artist", "TRACK": "/track"}


def get_item_snapshot(
    client: httpx.Client, item_type: str, deezer_id: str
) -> ItemSnapshot:
    """Busca um álbum, artista ou música no Deezer e devolve o que o card exibe."""
    try:
        body = _get_json(client, f"{_ITEM_PATHS[item_type]}/{deezer_id}")
    except (httpx.HTTPError, ValueError) as err:
        raise MusicUnavailableError from err
    # Ids desconhecidos voltam com status 200 e um corpo "error".
    if "error" in body or not body.get("id"):
        raise MusicItemNotFoundError

    if item_type == "ARTIST":
        title = body.get("name")
        return _snapshot(
            title,
            None,
            _first(body, "picture_xl", "picture_big", "picture_medium", "picture"),
            {body.get("id")},
        )

    artist = body.get("artist") if isinstance(body.get("artist"), dict) else {}
    artist_name = artist.get("name") or None
    contributors = body.get("contributors")
    artist_ids = {artist.get("id")}
    if isinstance(contributors, list):
        artist_ids |= {c.get("id") for c in contributors if isinstance(c, dict)}

    if item_type == "ALBUM":
        year = str(body.get("release_date") or "")[:4]
        subtitle = " · ".join(part for part in (artist_name, year) if part) or None
        return _snapshot(
            body.get("title"),
            subtitle,
            _first(body, "cover_xl", "cover_big", "cover_medium", "cover"),
            artist_ids,
        )

    album = body.get("album") if isinstance(body.get("album"), dict) else {}
    return _snapshot(
        body.get("title"),
        artist_name,
        _first(album, "cover_xl", "cover_big", "cover_medium", "cover"),
        artist_ids,
    )


def _first(data: dict[str, Any], *keys: str) -> str | None:
    return next((data[key] for key in keys if data.get(key)), None)


def _snapshot(title, subtitle, image_url, artist_ids) -> ItemSnapshot:
    if not isinstance(title, str) or not title.strip():
        raise MusicItemNotFoundError
    return ItemSnapshot(
        title=title.strip(),
        subtitle=subtitle,
        image_url=image_url or "",
        artist_ids=frozenset(str(i) for i in artist_ids if i is not None),
    )


def get_popular_artists(client: httpx.Client) -> list[ArtistRead]:
    data = _get_data(client, "/chart/0/artists", params={"limit": ARTIST_POPULAR_LIMIT})
    unique = _unique_by(data, lambda a: a.get("id"))[:ARTIST_POPULAR_LIMIT]
    return [
        ArtistRead(
            id=a["id"],
            name=a["name"],
            picture_url=a.get("picture_medium") or a.get("picture"),
        )
        for a in unique
    ]


def get_popular_tracks(client: httpx.Client) -> list[TrackRead]:
    data = _get_data(client, "/chart/0/tracks", params={"limit": TRACK_POPULAR_LIMIT})
    unique = _unique_by(
        data,
        lambda t: (
            normalize(t.get("title", "")),
            normalize((t.get("artist") or {}).get("name", "")),
        ),
    )[:TRACK_POPULAR_LIMIT]
    return [
        TrackRead(
            id=t["id"],
            title=t["title"],
            artist=t["artist"]["name"],
            album=t["album"]["title"],
            cover_url=t["album"].get("cover_medium") or t["album"].get("cover"),
            preview_url=t.get("preview") or None,
            genre_id=t.get("genre_id"),
        )
        for t in unique
    ]


def get_popular_albums(client: httpx.Client) -> list[AlbumRead]:
    """Deezer's album chart: suggestions to pick from before typing a search."""
    data = _get_data(client, "/chart/0/albums", params={"limit": ALBUM_POPULAR_LIMIT})
    valid = [a for a in data if str(a.get("id") or "").isdigit() and a.get("title")]
    unique = _unique_by(
        valid, lambda a: (normalize(a["title"]), normalize(_album_artist(a)))
    )[:ALBUM_POPULAR_LIMIT]
    return [
        AlbumRead(
            id=a["id"],
            title=a["title"],
            artist=_album_artist(a),
            cover_url=a.get("cover_medium") or a.get("cover"),
            record_type=a.get("record_type"),
        )
        for a in unique
    ]


def search_tracks(client: httpx.Client, q: str) -> list[TrackRead]:
    data = _get_data(client, "/search", params={"q": q})
    return [
        TrackRead(
            id=t["id"],
            title=t["title"],
            artist=t["artist"]["name"],
            album=t["album"]["title"],
            cover_url=t["album"].get("cover_medium") or t["album"].get("cover"),
            preview_url=t.get("preview") or None,
            genre_id=t.get("genre_id"),
        )
        for t in rank_tracks(data, q)
    ]


def get_track_preview_url(client: httpx.Client, track_id: str) -> str | None:
    now = time.monotonic()
    cached = _preview_cache.get(track_id)
    if cached and cached[0] > now:
        return cached[1]

    try:
        response = client.get(f"/track/{track_id}")
        response.raise_for_status()
    except httpx.HTTPError as err:
        raise HTTPException(status_code=502, detail=MUSIC_UNAVAILABLE_MESSAGE) from err

    # Unknown ids come back as 200 with an "error" body, so a missing preview covers both.
    preview = response.json().get("preview") or None
    if preview:
        if len(_preview_cache) >= PREVIEW_CACHE_MAX_ENTRIES:
            _preview_cache.clear()
        _preview_cache[track_id] = (now + PREVIEW_CACHE_SECONDS, preview)
    return preview


def rank_artists(artists: list[dict[str, Any]], q: str) -> list[dict[str, Any]]:
    query = normalize(q)
    unique = _unique_by(artists, lambda a: a.get("id"))
    indexed = list(enumerate(unique))
    indexed.sort(
        key=lambda pair: (
            _match_tier(normalize(pair[1].get("name", "")), query),
            -(pair[1].get("nb_fan") or 0),
            pair[0],
        )
    )
    return [artist for _, artist in indexed]


def rank_tracks(tracks: list[dict[str, Any]], q: str) -> list[dict[str, Any]]:
    query = normalize(q)
    unique = _unique_by(
        tracks,
        lambda t: (
            normalize(t.get("title", "")),
            normalize((t.get("artist") or {}).get("name", "")),
        ),
    )
    indexed = list(enumerate(unique))
    indexed.sort(
        key=lambda pair: (
            min(
                _match_tier(normalize(pair[1].get("title", "")), query),
                _match_tier(
                    normalize((pair[1].get("artist") or {}).get("name", "")), query
                ),
                _NAME_WORD,
            ),
            pair[0],
        )
    )
    return [track for _, track in indexed]


def normalize(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    without_accents = "".join(c for c in decomposed if not unicodedata.combining(c))
    return re.sub(r"\s+", " ", without_accents).strip().casefold()


def _match_tier(name: str, query: str) -> int:
    if not query:
        return _NAME_OTHER
    if name == query:
        return _NAME_EXACT
    if name.startswith(query):
        return _NAME_PREFIX
    if re.search(rf"\b{re.escape(query)}\b", name):
        return _NAME_WORD
    if query in name:
        return _NAME_CONTAINS
    return _NAME_OTHER


def _unique_by(items: list[dict[str, Any]], key) -> list[dict[str, Any]]:
    seen = set()
    unique = []
    for item in items:
        item_key = key(item)
        if item_key in seen:
            continue
        seen.add(item_key)
        unique.append(item)
    return unique


def _get_data(
    client: httpx.Client, path: str, params: dict[str, Any] | None = None
) -> list[dict[str, Any]]:
    try:
        response = client.get(path, params=params) if params else client.get(path)
        response.raise_for_status()
    except httpx.HTTPError as err:
        raise HTTPException(status_code=502, detail=MUSIC_UNAVAILABLE_MESSAGE) from err

    return response.json().get("data", [])


def _get_json(client: httpx.Client, path: str) -> dict[str, Any]:
    response = client.get(path)
    response.raise_for_status()
    body = response.json()
    return body if isinstance(body, dict) else {}
