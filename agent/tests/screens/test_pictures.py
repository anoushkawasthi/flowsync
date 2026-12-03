"""Telling a real JPEG or WebP, and its size."""

import struct

import pytest

from buildberry.screens.pictures import NotAPicture, read

from .conftest import picture


def test_jpeg_and_webp_as_a_canvas_writes_them() -> None:
    assert read(picture("mjpeg", 1600, 900)) == ("jpeg", 1600, 900)
    assert read(picture("libwebp", 1280, 720)) == ("webp", 1280, 720)


def webp(chunk: bytes, body: bytes) -> bytes:
    inner = b"WEBP" + chunk + struct.pack("<I", len(body)) + body
    return b"RIFF" + struct.pack("<I", len(inner)) + inner


def test_the_other_kinds_of_webp() -> None:
    lossless = struct.pack("<I", (1599) | (899 << 14))
    assert read(webp(b"VP8L", b"\x2f" + lossless + bytes(8))) == ("webp", 1600, 900)
    extended = bytes(4) + (1599).to_bytes(3, "little") + (899).to_bytes(3, "little")
    assert read(webp(b"VP8X", extended)) == ("webp", 1600, 900)


@pytest.mark.parametrize(
    "data",
    [
        b"",
        b"\xff\xd8\xff",
        b"\x89PNG\r\n\x1a\n" + bytes(40),
        b"\xff\xd8\xff\xe0\x00\x10JFIF\x00" + bytes(40),  # no end
        b"\xff\xd8\xff\xd9",  # no size
        webp(b"VP8 ", bytes(20))[:-3],  # cut off
        webp(b"VP8 ", bytes(20)),  # broken
        webp(b"ABCD", bytes(20)),
    ],
)
def test_anything_else_is_refused(data: bytes) -> None:
    with pytest.raises(NotAPicture):
        read(data)
