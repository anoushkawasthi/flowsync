"""Made-up pictures of a shared screen, for `program.py --screens`: a made-up canteen app, drawn here, with no real
screen or name in it.

When the sample's job, its idea about GraphQL and its idea about dark mode come onto the board, a moment later each gets
a picture, the way the real program gives them one. The job and GraphQL share the app's order page, as two cards can,
and dark mode gets the same page in dark.
"""

import asyncio
from fractions import Fraction

import av
import numpy as np

from buildberry.bus import Bus
from buildberry.contracts.events import Screen, ScreenShown, StepMade
from buildberry.contracts.inside import MeetingStarted
from buildberry.screens.saved import save_list, save_picture

WIDTH, HEIGHT = 1600, 900
LATER_SECONDS = 1.2
"""A card comes a few seconds after the words, and its picture a moment after the card."""
WANTED = {
    "card-ready-message": "screen-order-page",
    "card-graphql": "screen-order-page",
    "card-dark-mode": "screen-order-page-dark",
}


def draw(dark: bool) -> bytes:
    """The order page of a made-up canteen app, as WebP."""
    paper, ink, side, strong = ((24, 20, 28), (240, 236, 242), (44, 36, 50), (230, 120, 40)) if dark else (
        (250, 248, 246), (40, 30, 44), (236, 230, 238), (220, 90, 20))  # fmt: skip
    picture = np.empty((HEIGHT, WIDTH, 3), np.uint8)
    picture[:] = paper

    def box(left: int, top: int, width: int, height: int, colour: tuple[int, int, int]) -> None:
        picture[top : top + height, left : left + width] = colour

    box(0, 0, WIDTH, 84, strong)  # the app's bar
    box(48, 30, 220, 24, paper)
    box(0, 84, 320, HEIGHT - 84, side)  # the menu
    for row in range(6):
        box(40, 140 + row * 70, 200 - row * 12, 18, ink)
    for row in range(4):  # orders
        top = 140 + row * 150
        box(380, top, 1160, 120, side)
        box(410, top + 30, 420, 22, ink)
        box(410, top + 70, 260, 16, ink)
        box(1330, top + 38, 170, 46, strong)  # the button somebody wants changed
    return _webp(picture)


def _webp(pixels: np.ndarray) -> bytes:
    context = av.CodecContext.create("libwebp", "w")
    context.width, context.height, context.pix_fmt, context.time_base = WIDTH, HEIGHT, "yuv420p", Fraction(1, 1)
    frame = av.VideoFrame.from_ndarray(pixels, format="rgb24").reformat(format="yuv420p")
    frame.pts = 0
    return b"".join(bytes(packet) for packet in [*context.encode(frame), *context.encode(None)])


async def share(bus: Bus) -> None:
    """Give the wanted cards their pictures when they come."""
    meeting: str | None = None
    saved: dict[str, Screen] = {}
    with bus.subscribe(MeetingStarted, StepMade) as messages:
        async for message in messages:
            if isinstance(message, MeetingStarted):
                meeting, saved = message.meeting.id, {}
                continue
            for card in message.cards:
                name = WANTED.get(card.id)
                if meeting is None or name is None or (name in saved and card.id in saved[name].cards):
                    continue
                await asyncio.sleep(LATER_SECONDS)
                before = saved.get(name)
                if before is None:
                    save_picture(name, "webp", draw(dark=name.endswith("dark")))
                cards = (*before.cards, card.id) if before else (card.id,)
                saved[name] = Screen(id=name, at=message.step.at, width=WIDTH, height=HEIGHT, cards=cards)
                save_list(meeting, list(saved.values()))
                bus.publish(ScreenShown(at=None, screen=saved[name]))
