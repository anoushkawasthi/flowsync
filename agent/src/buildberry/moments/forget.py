"""Deletes what's too old, and a meeting's voices when somebody asks.

| What | Where | Kept |
|---|---|---|
| The whole sound of a meeting | `sound/` | `keep_sound_days` |
| The lines of a meeting, and what the agent was asked and answered | the hub's store | `keep_text_days` |
| What Claude was sent and what it replied | `traces/` | `keep_text_days` |
| Clips | `clips/` | until somebody deletes that meeting's voices |
| Pictures of shared screens | `screens/` | the same. `hub/routes/clips.py` deletes them with the voices |

With no number of days, or one that isn't above zero, nothing of that kind is deleted.
"""

import logging
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from pathlib import Path

from ..bus import Bus
from ..claude import trace
from ..contracts.decision import DecisionRecord
from ..contracts.inside import ClipCut, ForgetTalk
from ..hub.store import Store
from ..places import data_folder
from ..sound.saver import sound_file
from .clips import MomentsSettings, clip_file, clip_of

log = logging.getLogger(__name__)


def forget_old(bus: Bus, store: Store, settings: MomentsSettings, now: datetime) -> None:
    """Delete what's too old by now. A meeting that's on loses nothing."""
    if settings.keep_sound_days > 0:
        on = {sound_file(meeting.id) for meeting in store.meetings() if meeting.length is None}
        before = now - timedelta(days=settings.keep_sound_days)
        for path in data_folder("sound").glob("meeting-*.wav"):
            if path not in on and path.stat().st_mtime < before.timestamp():
                _delete(path)

    if settings.keep_text_days > 0:
        before = now - timedelta(days=settings.keep_text_days)
        bus.publish(ForgetTalk(before=before))
        for path in trace.folder().glob("????-??-??.jsonl"):
            if path.stem < before.astimezone(UTC).date().isoformat():
                _delete(path)

    for record in store.records().values():  # so that no page shows a player for a file that isn't there
        moment = record.private.moment
        if moment and moment.clip and not clip_file(moment.clip).exists():
            bus.publish(ClipCut(decision=record.shared.id, clip=None, no_clip="deleted"))


def delete_voices(meeting: str, records: Iterable[DecisionRecord]) -> None:
    """Delete the sound and the clips of a meeting that's over. The records have to be told."""
    sound_file(meeting).unlink(missing_ok=True)
    for record in records:
        if record.shared.meeting_id == meeting:
            clip_file(clip_of(record.shared.id)).unlink(missing_ok=True)


def _delete(path: Path) -> None:
    try:
        path.unlink(missing_ok=True)
    except OSError:
        log.exception("%s is too old and can't be deleted", path)
    else:
        log.info("%s was too old and is deleted", path)
