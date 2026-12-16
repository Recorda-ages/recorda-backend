"""Corte de MP3 em quadros inteiros, com bytes sintéticos (sem rede)."""

import pytest

from app.core.mp3 import cut_mp3, iter_frames, mp3_duration, parse_frame_header
from tests.factories import (
    MP3_MPEG1_HEADER,
    MP3_MPEG2_HEADER,
    MP3_MPEG25_HEADER,
    mp3_bytes,
)

MPEG1_FRAME = 1152 / 44100


@pytest.mark.parametrize(
    ("header", "length", "duration"),
    [
        (MP3_MPEG1_HEADER, 417, 1152 / 44100),
        (MP3_MPEG2_HEADER, 208, 576 / 22050),
        (MP3_MPEG25_HEADER, 417, 576 / 11025),
    ],
)
def test_parses_mpeg_versions(header, length, duration):
    parsed = parse_frame_header(header)

    assert parsed.length == length
    assert parsed.duration == pytest.approx(duration)


def test_padding_adds_one_byte():
    padded = bytes([0xFF, 0xFB, 0x92, 0x00])

    assert parse_frame_header(padded).length == 418


@pytest.mark.parametrize(
    "header",
    [
        b"\xff",  # curto demais
        bytes([0x00, 0xFB, 0x90, 0x00]),  # sem sincronismo
        bytes([0xFF, 0xEB, 0x90, 0x00]),  # versão reservada
        bytes([0xFF, 0xFD, 0x90, 0x00]),  # Layer II
        bytes([0xFF, 0xFB, 0x00, 0x00]),  # bitrate livre
        bytes([0xFF, 0xFB, 0xF0, 0x00]),  # bitrate inválido
        bytes([0xFF, 0xFB, 0x9C, 0x00]),  # taxa de amostragem reservada
        bytes([0xFF, 0xFB, 0x90, 0x02]),  # ênfase reservada
    ],
)
def test_rejects_invalid_headers(header):
    assert parse_frame_header(header) is None


def test_cut_keeps_whole_frames_up_to_the_duration():
    data = mp3_bytes(200)

    clip = cut_mp3(data, 1)

    frames = int(1 / MPEG1_FRAME)  # 38 quadros cabem em 1 s
    assert len(clip) == frames * 417
    assert mp3_duration(clip) <= 1
    assert data.startswith(clip)


def test_cut_skips_id3_tag_and_info_frame():
    data = mp3_bytes(100, id3=True, info_frame=True)

    clip = cut_mp3(data, 2)

    assert clip[:2] == b"\xff\xfb"
    assert b"Info" not in clip and b"ID3" not in clip
    assert len(clip) == int(2 / MPEG1_FRAME) * 417


def test_id3_footer_flag_and_bad_size_are_handled():
    frames = mp3_bytes(5)
    footer_tag = b"ID3\x04\x00\x10\x00\x00\x00\x02" + bytes(2) + bytes(10)
    assert cut_mp3(footer_tag + frames, 10) == frames
    # Tamanho fora do formato syncsafe: não é tag, ressincroniza no primeiro quadro.
    broken = b"ID3\x03\x00\x00\x80\x00\x00\x00"
    assert cut_mp3(broken + frames, 10) == frames


def test_resyncs_after_garbage_and_drops_truncated_tail():
    data = b"lixo" + mp3_bytes(3) + MP3_MPEG1_HEADER + bytes(10)

    assert [start for start, _ in iter_frames(data)] == [4, 421, 838]
    assert cut_mp3(data, 60) == mp3_bytes(3)


def test_empty_or_unknown_input_gives_empty_clip():
    assert cut_mp3(b"", 5) == b""
    assert cut_mp3(b"not an mp3 at all", 5) == b""


def test_cut_longer_than_file_returns_every_frame():
    data = mp3_bytes(10, header=MP3_MPEG2_HEADER)

    assert cut_mp3(data, 16) == data
