"""Corte de MP3 em quadros inteiros, sem recodificar.

Lê os cabeçalhos dos quadros MPEG-1, MPEG-2 e MPEG-2.5 Layer III e devolve os
primeiros quadros até a duração pedida. Uma tag ID3v2 no início é descartada, assim
como o quadro Xing/Info, que descreve o arquivo inteiro e faria o player mostrar a
duração da prévia completa.
"""

from dataclasses import dataclass

# Bitrates em kbps por índice, para Layer III.
_BITRATES_V1 = (0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320)
_BITRATES_V2 = (0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160)
_SAMPLE_RATES = {
    3: (44100, 48000, 32000),  # MPEG-1
    2: (22050, 24000, 16000),  # MPEG-2
    0: (11025, 12000, 8000),  # MPEG-2.5
}
_LAYER_III = 1
_HEADER_SIZE = 4
# Tolerância de arredondamento ao somar durações de quadros.
_EPSILON = 1e-6


@dataclass(frozen=True)
class FrameHeader:
    length: int
    duration: float


def parse_frame_header(header: bytes) -> FrameHeader | None:
    """Comprimento e duração do quadro, ou None se os 4 bytes não forem um cabeçalho."""
    if len(header) < _HEADER_SIZE:
        return None
    b1, b2, b3 = header[1], header[2], header[3]
    if header[0] != 0xFF or (b1 & 0xE0) != 0xE0:
        return None
    version = (b1 >> 3) & 0b11
    layer = (b1 >> 1) & 0b11
    bitrate_index = (b2 >> 4) & 0x0F
    sample_rate_index = (b2 >> 2) & 0b11
    padding = (b2 >> 1) & 1
    if (
        version not in _SAMPLE_RATES
        or layer != _LAYER_III
        or bitrate_index in (0, 15)
        or sample_rate_index == 3
        or (b3 & 0b11) == 2  # ênfase reservada
    ):
        return None
    sample_rate = _SAMPLE_RATES[version][sample_rate_index]
    if version == 3:
        bitrate = _BITRATES_V1[bitrate_index] * 1000
        samples = 1152
    else:
        bitrate = _BITRATES_V2[bitrate_index] * 1000
        samples = 576
    length = (samples // 8) * bitrate // sample_rate + padding
    return FrameHeader(length=length, duration=samples / sample_rate)


def _skip_id3v2(data: bytes) -> int:
    """Posição logo depois da tag ID3v2, ou 0 se não houver tag."""
    if len(data) < 10 or data[:3] != b"ID3":
        return 0
    size_bytes = data[6:10]
    if any(byte & 0x80 for byte in size_bytes):
        return 0
    size = 0
    for byte in size_bytes:
        size = (size << 7) | byte
    footer = 10 if data[5] & 0x10 else 0
    return 10 + size + footer


def _is_info_frame(frame: bytes) -> bool:
    """Quadro Xing/Info (VBR ou LAME), sem áudio, no começo do arquivo."""
    head = frame[:64]
    return b"Xing" in head or b"Info" in head


def iter_frames(data: bytes):
    """Gera (início, cabeçalho) de cada quadro válido, ressincronizando no lixo."""
    position = _skip_id3v2(data)
    size = len(data)
    while position + _HEADER_SIZE <= size:
        header = parse_frame_header(data[position : position + _HEADER_SIZE])
        if header is None or position + header.length > size:
            if header is not None:
                return  # último quadro truncado
            position += 1
            continue
        yield position, header
        position += header.length


def cut_mp3(data: bytes, seconds: float) -> bytes:
    """Quadros inteiros do início do MP3 cuja duração somada não passa de `seconds`."""
    parts: list[bytes] = []
    total = 0.0
    first = True
    for start, header in iter_frames(data):
        frame = data[start : start + header.length]
        if first:
            first = False
            if _is_info_frame(frame):
                continue
        if total + header.duration > seconds + _EPSILON:
            break
        parts.append(frame)
        total += header.duration
    return b"".join(parts)


def mp3_duration(data: bytes) -> float:
    """Duração somada de todos os quadros."""
    return sum(header.duration for _, header in iter_frames(data))
