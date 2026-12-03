"""Says whether some bytes are a real JPEG or WebP picture, and how big it is, without any package for pictures.

Only what a browser's canvas writes has to be read here, so a picture that's unusual in some way may be refused.
"""

import struct
from typing import Literal

type Kind = Literal["jpeg", "webp"]

MEDIA_TYPES: dict[Kind, str] = {"jpeg": "image/jpeg", "webp": "image/webp"}
ENDINGS: dict[Kind, str] = {"jpeg": ".jpg", "webp": ".webp"}

# The JPEG markers that start a frame and say its size. C4, C8 and CC are something else.
_FRAMES = {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
# Markers that stand alone, without a length.
_ALONE = {0x01, *range(0xD0, 0xD8)}


class NotAPicture(ValueError):
    """It isn't a JPEG or WebP that can be read."""


def read(data: bytes) -> tuple[Kind, int, int]:
    """What kind of picture it is, and its width and height in pixels."""
    if data.startswith(b"\xff\xd8\xff"):
        width, height = _jpeg(data)
        return "jpeg", width, height
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        width, height = _webp(data)
        return "webp", width, height
    raise NotAPicture("it's neither a JPEG nor a WebP")


def _jpeg(data: bytes) -> tuple[int, int]:
    if not data.rstrip(b"\x00").endswith(b"\xff\xd9"):
        raise NotAPicture("the JPEG has no end")
    at = 2
    while at + 4 <= len(data):
        if data[at] != 0xFF:
            raise NotAPicture("the JPEG is broken")
        marker = data[at + 1]
        if marker == 0xFF:  # a filler byte
            at += 1
            continue
        if marker in _ALONE:
            at += 2
            continue
        (length,) = struct.unpack(">H", data[at + 2 : at + 4])
        if length < 2:
            raise NotAPicture("the JPEG is broken")
        if marker in _FRAMES:
            if at + 9 > len(data):
                break
            height, width = struct.unpack(">HH", data[at + 5 : at + 9])
            if not width or not height:
                raise NotAPicture("the JPEG has no size")
            return width, height
        if marker in (0xD9, 0xDA):  # the end, or the picture itself, before any frame
            break
        at += 2 + length
    raise NotAPicture("the JPEG says nothing about its size")


def _webp(data: bytes) -> tuple[int, int]:
    (size,) = struct.unpack("<I", data[4:8])
    if size + 8 != len(data) or len(data) < 30:
        raise NotAPicture("the WebP is cut off or too long")
    chunk = data[12:16]
    if chunk == b"VP8 ":
        if data[23:26] != b"\x9d\x01\x2a":
            raise NotAPicture("the WebP is broken")
        width, height = struct.unpack("<HH", data[26:30])
        return width & 0x3FFF, height & 0x3FFF
    if chunk == b"VP8L":
        if data[20] != 0x2F:
            raise NotAPicture("the WebP is broken")
        (bits,) = struct.unpack("<I", data[21:25])
        return (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
    if chunk == b"VP8X":
        width = int.from_bytes(data[24:27], "little") + 1
        height = int.from_bytes(data[27:30], "little") + 1
        return width, height
    raise NotAPicture("the WebP is of an unknown kind")
