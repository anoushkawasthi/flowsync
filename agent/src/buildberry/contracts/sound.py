"""Sound between the program and whatever is the meeting's microphone and speaker.

That's a page in the room, or the small program next to the agent's own browser in a Meet call. Both do the same
thing over a websocket of their own, apart from the board's. The program never touches a sound device.

**Text frames** carry the messages below as JSON. **Binary frames** carry sound, one piece of 20 ms each:

    4 bytes   the piece's number, unsigned, smallest byte first
    the rest  the samples: one channel, 16 bits each, signed, smallest byte first

Microphone pieces have 16,000 samples a second, so 644 bytes in all. Voice pieces have 24,000, so 964 bytes. A
binary frame of any other size is refused. `pack_piece` and `unpack_piece` do this for Python.

**Microphone.** The sender numbers its pieces from 0 and never starts again while it has the microphone, even after a
lost connection. It keeps every piece until a `sound_ack` covers it, up to 60 seconds of them. After a lost
connection it sends `sound_hello` again with the same `stream`, waits for the `sound_ack`, and goes on from `next`.
If it no longer has that piece, it goes on from the oldest one it has, and the program marks the gap. The meeting's
clock is counted from the numbers: 20 ms for each piece since the one the meeting began with. If another page takes
over the microphone, its numbers start at 0 and the clock goes on from where it was.

**Voice.** The program sends `play`, then that play's pieces numbered from 0, then `play_sent`. The pieces between a
`play` and the next one belong to it, so they need no other name. The last piece is filled up with silence. The
receiver reports with `played` a few times a second, when it has played everything, and when it's told to stop.
"""

import struct
from typing import Annotated, Literal

from pydantic import Field

from .base import AnswerId, PageId, Pattern, PlayId, Text

PIECE_MS = 20
MICROPHONE_RATE = 16_000
VOICE_RATE = 24_000
KEEP_MS = 60_000
"""How much unconfirmed sound the sender keeps while it's offline."""

MICROPHONE_BYTES = MICROPHONE_RATE * PIECE_MS // 1000 * 2
VOICE_BYTES = VOICE_RATE * PIECE_MS // 1000 * 2

_NUMBER = struct.Struct("<I")


def pack_piece(number: int, samples: bytes) -> bytes:
    """The binary frame for one `sound_piece`."""
    if len(samples) not in (MICROPHONE_BYTES, VOICE_BYTES):
        raise ValueError(f"a piece of sound can't have {len(samples)} bytes")
    return _NUMBER.pack(number) + samples


def unpack_piece(frame: bytes, *, size: int) -> tuple[int, bytes]:
    """The number and the samples in one binary frame. `size` is MICROPHONE_BYTES or VOICE_BYTES."""
    if len(frame) != _NUMBER.size + size:
        raise ValueError(f"a frame of {len(frame)} bytes isn't a piece of {size} bytes of sound")
    (number,) = _NUMBER.unpack_from(frame)
    return number, frame[_NUMBER.size :]


# From the microphone and speaker to the program


class SoundHello(Pattern):
    """The first message on every sound connection. The answer is `sound_ack` or `sound_closed`."""

    type: Literal["sound_hello"] = "sound_hello"
    stream: str = Field(
        min_length=1,
        max_length=64,
        description="Made up when the microphone opens, such as a random UUID, and the same after a lost "
        "connection. The piece numbers belong to it.",
    )
    source: Literal["page", "meet"]
    page: PageId | None = Field(
        description="The page's ID from its `hello`, or null for Meet. After a lost connection it may be new."
    )
    take_over: bool = Field(
        default=False,
        description="Take the microphone from whichever page has it. Only after a person asked for that.",
    )


class Played(Pattern):
    """How much of a play was really heard. This is the only source of what the agent has said."""

    type: Literal["played"] = "played"
    play: PlayId
    heard_ms: int = Field(ge=0, description="Milliseconds of it that came out of the speaker.")
    state: Literal["playing", "finished", "stopped"] = Field(
        description="`finished`: all of it was heard. `stopped`: the answer to `stop_playing`. No more comes "
        "out, and this is the last word on this play."
    )


class SoundEnd(Pattern):
    """The microphone is closed on purpose. A connection that drops without this will be back."""

    type: Literal["sound_end"] = "sound_end"


type SoundToProgram = Annotated[SoundHello | Played | SoundEnd, Field(discriminator="type")]


# From the program to the microphone and speaker


class SoundAck(Pattern):
    """Which microphone pieces have arrived. Sent after `sound_hello`, and a few times a second from then on."""

    type: Literal["sound_ack"] = "sound_ack"
    next: int = Field(ge=0, description="The next piece it's waiting for. The sender can drop all before it.")


class Play(Pattern):
    """A new stretch of sound starts. Its pieces follow."""

    type: Literal["play"] = "play"
    play: PlayId
    answer: AnswerId | None = Field(
        description="The answer it's part of, or null for anything else, such as a short `one second`."
    )


class PlaySent(Pattern):
    """The last piece of this play has been sent."""

    type: Literal["play_sent"] = "play_sent"
    play: PlayId
    pieces: int = Field(ge=0, description="How many there were.")


class StopPlaying(Pattern):
    """Be silent at once and throw away what hasn't been played. The answer is `played` with `stopped`."""

    type: Literal["stop_playing"] = "stop_playing"
    play: PlayId


class SoundClosed(Pattern):
    """The program takes no more sound on this connection. Don't connect again without a person asking."""

    type: Literal["sound_closed"] = "sound_closed"
    because: Literal["in_use", "taken_over", "meeting_ended", "not_valid"] = Field(
        description="`in_use`: another page has the microphone, and `take_over` would take it. `taken_over`: "
        "another page took it. `not_valid`: a message or piece didn't follow this pattern."
    )
    message: Text = Field(description="The same in plain words, to show to a person.")


type SoundFromProgram = Annotated[SoundAck | Play | PlaySent | StopPlaying | SoundClosed, Field(discriminator="type")]
