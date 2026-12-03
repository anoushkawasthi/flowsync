"""The sound devices beside the agent's browser, through PulseAudio's own library or PipeWire's copy of it.

Each call waits until the device has taken or given its sound, so a device belongs to one thread. Nothing here runs in
the program: only the bridge touches a device.
"""

import ctypes
from ctypes import POINTER, byref, c_char_p, c_int, c_size_t, c_uint8, c_uint32, c_uint64, c_void_p

from ..brand import brand
from ..contracts.sound import MICROPHONE_BYTES, MICROPHONE_RATE, PIECE_MS, VOICE_BYTES, VOICE_RATE

MOUTH_PIECES = 3
"""How many pieces wait in the speaker. More of them hold out longer on a busy server, and make an answer later."""

_PLAYBACK, _RECORD = 1, 2
_S16LE = 3
_ANY = 0xFFFFFFFF


class DeviceError(Exception):
    """A sound device isn't there, or it's gone."""


class _Spec(ctypes.Structure):
    _fields_ = (("format", c_int), ("rate", c_uint32), ("channels", c_uint8))


class _Buffer(ctypes.Structure):
    _fields_ = tuple((name, c_uint32) for name in ("maxlength", "tlength", "prebuf", "minreq", "fragsize"))


def _library() -> ctypes.CDLL:
    try:
        library = ctypes.CDLL("libpulse-simple.so.0")
    except OSError:
        raise DeviceError("PulseAudio's library, libpulse-simple, isn't installed.") from None
    library.pa_simple_new.restype = c_void_p
    library.pa_simple_new.argtypes = (
        *(c_char_p, c_char_p, c_int, c_char_p, c_char_p),
        *(POINTER(_Spec), c_void_p, POINTER(_Buffer), POINTER(c_int)),
    )
    for name in ("pa_simple_read", "pa_simple_write"):
        getattr(library, name).argtypes = (c_void_p, c_void_p, c_size_t, POINTER(c_int))
    library.pa_simple_flush.argtypes = (c_void_p, POINTER(c_int))
    library.pa_simple_get_latency.restype = c_uint64
    library.pa_simple_get_latency.argtypes = (c_void_p, POINTER(c_int))
    library.pa_simple_free.argtypes = (c_void_p,)
    library.pa_simple_free.restype = None
    library.pa_strerror.restype = c_char_p
    return library


class _Stream:
    def __init__(self, device: str, direction: int, rate: int, buffer: _Buffer) -> None:
        self._library = _library()
        self._error = c_int()
        self._stream = self._library.pa_simple_new(
            None,
            brand().product.name.encode(),
            direction,
            device.encode(),
            b"bridge",
            byref(_Spec(_S16LE, rate, 1)),
            None,
            byref(buffer),
            byref(self._error),
        )
        if not self._stream:
            raise DeviceError(f"{device}: {self._why()}")

    def close(self) -> None:
        if self._stream:
            self._library.pa_simple_free(self._stream)
            self._stream = None

    def _why(self) -> str:
        return str(self._library.pa_strerror(self._error).decode())

    def _check(self, result: int) -> None:
        if result < 0:
            raise DeviceError(self._why())


class PulseEars(_Stream):
    """What's played into a speaker, or what a microphone hears. `device` is the name of a source."""

    def __init__(self, device: str) -> None:
        super().__init__(device, _RECORD, MICROPHONE_RATE, _Buffer(_ANY, _ANY, _ANY, _ANY, MICROPHONE_BYTES))
        self._piece = ctypes.create_string_buffer(MICROPHONE_BYTES)

    def read(self) -> bytes:
        self._check(self._library.pa_simple_read(self._stream, self._piece, MICROPHONE_BYTES, byref(self._error)))
        return self._piece.raw


class PulseMouth(_Stream):
    """A speaker. `device` is the name of a sink."""

    def __init__(self, device: str) -> None:
        ahead = MOUTH_PIECES * VOICE_BYTES
        super().__init__(device, _PLAYBACK, VOICE_RATE, _Buffer(_ANY, ahead, VOICE_BYTES, VOICE_BYTES, _ANY))

    def write(self, samples: bytes) -> None:
        self._check(self._library.pa_simple_write(self._stream, samples, len(samples), byref(self._error)))

    def waiting_ms(self) -> int:
        self._error.value = 0
        latency = int(self._library.pa_simple_get_latency(self._stream, byref(self._error)))
        if self._error.value:
            raise DeviceError(self._why())
        return min(latency // 1000, 50 * PIECE_MS)

    def drop(self) -> None:
        self._check(self._library.pa_simple_flush(self._stream, byref(self._error)))
