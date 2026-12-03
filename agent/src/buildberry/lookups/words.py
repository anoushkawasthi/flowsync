from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

from ..notes.names import tidy

MOST = 1500
TITLE = 70


def plain(text: str) -> str:
    text = tidy(text)
    return text if len(text) <= TITLE else f"{text[: TITLE - 1].rstrip()}…"


def quoted(text: str) -> str:
    text = plain(text.replace('"', "'"))
    return f'"{text}"'


def ago(then: datetime, now: datetime) -> str:
    hours = int((now - then).total_seconds() // 3600)
    if hours < 1:
        return "less than an hour"
    count, unit = (hours // 24, "day") if hours >= 24 else (hours, "hour")
    return f"{count} {unit}{'' if count == 1 else 's'}"


@dataclass(frozen=True)
class Section:
    head: str
    lines: tuple[str, ...]
    more: int = 0


def write(top: str, sections: Sequence[Section]) -> str:
    shown = [min(len(section.lines), MOST // 3) for section in sections]
    while True:
        blocks = [top]
        for section, count in zip(sections, shown, strict=True):
            lines = [section.head] if section.head else []
            lines.extend(f"- {line}" for line in section.lines[:count])
            if more := section.more + len(section.lines) - count:
                lines.append(f"- and {more} more.")
            blocks.append("\n".join(lines))
        text = "\n\n".join(blocks)
        if len(text) <= MOST:
            return text
        shown[max(range(len(shown)), key=shown.__getitem__)] -= 1
