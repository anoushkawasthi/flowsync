"""What the agent does in Slack: it reads a thread it's tagged in, and saves a decision once a person presses a button.

    tagged      → "Reading the thread…" → the decision with Final, Just an idea and Not right, or an answer
    Final       → compared with the older decisions → saved, or first asked: Replace, Keep both or Cancel
    Just an idea → saved as an idea
    Not right   → thrown away

Nothing is saved before a press. The record goes to the hub, which saves it like one from a meeting, and the agent
waits until it has.
"""

import asyncio
import logging
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import uuid4

from ..bus import Bus
from ..claude import Claude, ClaudeError
from ..conflicts.compare import compare
from ..contracts.decision import DecisionRecord, PrivateDecision, RejectedOption, SharedDecision
from ..contracts.inside import RecordSaved, RecordWritten
from ..notes.names import People, tidy
from ..notes.words import name_for
from ..settings import Settings
from . import messages
from .drafts import Draft, Drafts, Older, Stage
from .read import Message, Said, Save, clashes_made_up, made_up, read
from .web import SlackError, Web

log = logging.getLogger(__name__)

MOST_MESSAGES = 100
"""The newest messages of a thread that are read."""

_TAG = re.compile(r"<@([A-Z0-9]+)(?:\|[^>]*)?>")
_LINK = re.compile(r"<(?:[^|>]*\|)?([^>]*)>")

CANT_READ = "I couldn't read the thread just now. Tag me again in a minute."
CANT_SAVE = "It couldn't be saved just now. Press again to try once more."
NOT_COMPARED = "It couldn't be compared with the older decisions, so it was saved without that."
GONE = "This one was thrown away after a week. Tag me again to save it."
LATE = "Somebody pressed a button on this already, so this press changed nothing."


FROM: dict[str, Stage] = {
    messages.FINAL: "waiting",
    messages.IDEA: "waiting",
    messages.NOT_RIGHT: "waiting",
    messages.REPLACE: "asking",
    messages.KEEP_BOTH: "asking",
    messages.CANCEL: "asking",
}
"""The stage in which each button works."""
TO: dict[str, Stage] = {messages.FINAL: "comparing", messages.NOT_RIGHT: "done", messages.CANCEL: "done"}
"""The stage that a press moves to at once. Any other moves to `saving`."""


class SlackSettings(Settings):
    address: str = ""
    made_up_replies: bool = False
    keep_days: float = 7
    save_seconds: float = 15.0


class SaveFailed(Exception):
    """The hub didn't save a record in time, or refused it."""


class Work:
    def __init__(
        self,
        bus: Bus,
        web: Web,
        claude: Claude,
        settings: SlackSettings,
        address: str,
        records: Mapping[str, DecisionRecord],
        drafts: Drafts,
        me: str,
    ) -> None:
        """`me` is the agent's own user ID in the workspace."""
        self._bus = bus
        self._web = web
        self._claude = claude
        self._settings = settings
        self._address = address
        self._records = dict(records)
        self._drafts = drafts
        self._me = me
        self._waiting: dict[str, list[asyncio.Future[None]]] = {}

    # What arrives

    def take(self, message: RecordSaved) -> None:
        record = message.record
        self._records[record.shared.id] = record
        for waiting in self._waiting.pop(record.shared.id, []):
            if not waiting.done():
                waiting.set_result(None)

    async def handle(self, kind: str, payload: dict[str, Any]) -> None:
        now = datetime.now(UTC)
        if kind == "events_api":
            event = payload.get("event", {})
            if event.get("type") != "app_mention" or event.get("user") == self._me:
                return
            if self._drafts.is_new(str(payload.get("event_id") or event.get("ts")), now):
                await self._tagged(event)
        elif kind == "interactive" and payload.get("type") == "block_actions":
            actions = payload.get("actions") or [{}]
            channel = payload.get("container", {}).get("channel_id") or payload.get("channel", {}).get("id", "")
            ts = payload.get("container", {}).get("message_ts", "")
            user = payload.get("user", {}).get("id", "")
            await self._pressed(str(actions[0].get("action_id")), str(actions[0].get("value")), user, channel, ts)

    def throw_away_old(self) -> None:
        self._drafts.throw_away(datetime.now(UTC) - timedelta(days=self._settings.keep_days))

    # A tag

    async def _tagged(self, event: dict[str, Any]) -> None:
        channel, tagged_at = str(event["channel"]), str(event["ts"])
        thread = str(event.get("thread_ts") or tagged_at)
        answer = await self._web.post(channel, thread, *messages.reading())
        try:
            found = await self._web.thread(channel, thread, MOST_MESSAGES)
            found = [one for one in found if float(one.get("ts", 0)) <= float(tagged_at)] or [event]
            names = await self._names([*found, event])
            said = [
                Message(who=_first(names, one.get("user")), text=self._words(one, names))
                for one in found
                if not one.get("bot_id") and one.get("user") != self._me
            ]
            asked = self._words(event, names)
            shared = self._shared()
            if self._settings.made_up_replies:
                result = made_up(said, asked, shared)
            else:
                result = await read(self._claude, said, asked, shared)
        except (SlackError, ClaudeError) as problem:
            log.warning("A Slack thread couldn't be read: %s", problem)
            await self._web.update(channel, answer, *messages.plain(CANT_READ))
            return
        if isinstance(result, Said):
            used = [shared[name] for name in result.records if name in shared]
            await self._web.update(channel, answer, *messages.answer(result.text, used, self._address))
            return
        draft = _draft(result, channel, thread, answer, names)
        self._drafts.put(draft)
        await self._web.update(channel, answer, *messages.draft(draft))

    async def _names(self, found: Sequence[dict[str, Any]]) -> dict[str, list[str]]:
        """The names of everyone who wrote in the thread or was tagged in it, but the agent's."""
        users = {str(one["user"]) for one in found if one.get("user")}
        users |= {user for one in found for user in _TAG.findall(str(one.get("text", "")))}
        users.discard(self._me)
        ordered = sorted(users)
        looked = await asyncio.gather(*(self._web.name_of(user) for user in ordered), return_exceptions=True)
        return {user: names if isinstance(names, list) else [] for user, names in zip(ordered, looked, strict=True)}

    def _words(self, message: dict[str, Any], names: Mapping[str, list[str]]) -> str:
        """The text with each tag as the person's name, and the agent's own tag left out."""

        def person(found: re.Match[str]) -> str:
            user = found[1]
            return "" if user == self._me else f"@{_first(names, user)}"

        text = _TAG.sub(person, str(message.get("text", "")))
        return tidy(_LINK.sub(r"\1", text).replace("&lt;", "<").replace("&gt;", ">").replace("&amp;", "&"))

    # A press

    async def _pressed(self, action: str, name: str, user: str, channel: str, ts: str) -> None:
        draft = self._drafts.get(name)
        if draft is None:
            if channel and ts:
                await self._web.update(channel, ts, *messages.plain(GONE))
            return
        if FROM.get(action) != draft.stage:  # a second press, or one on a message that has changed since
            if user:
                await self._web.tell(draft.channel, user, LATE)
            return
        # Changed before anything is awaited, so a press that comes now finds it.
        draft.stage = TO.get(action, "saving")
        self._drafts.put(draft)
        by = await self._name_of(user)
        if action == messages.NOT_RIGHT:
            await self._web.update(
                draft.channel, draft.message, *messages.plain(f"Not saved: {by} said it isn't right.")
            )
        elif action == messages.CANCEL:
            await self._web.update(draft.channel, draft.message, *messages.plain(f"Not saved: {by} cancelled it."))
        elif action == messages.IDEA:
            await self._save(draft, "idea", by)
        elif action == messages.FINAL:
            await self._compare(draft, by)
        else:
            await self._save(draft, "final", by, "replace" if action == messages.REPLACE else "keep_both")

    async def _name_of(self, user: str) -> str:
        try:
            names = await self._web.name_of(user)
        except SlackError:
            names = []
        return names[0] if names else "Somebody"

    async def _compare(self, draft: Draft, by: str) -> None:
        await self._web.update(draft.channel, draft.message, *messages.comparing(draft))
        older = [one.shared for one in self._records.values() if one.shared.status == "final"]
        new = f"{draft.title}: {draft.choice}"
        notes: list[str] = []
        try:
            if self._settings.made_up_replies:
                against = [
                    Older(record=one.id, title=one.title, reason=why) for one, why in clashes_made_up(new, older)
                ]
            else:
                found = await compare(self._claude, new, None, older) if older else ()
                against = [Older(record=one.record, title=one.title, reason=one.reason) for one in found]
        except ClaudeError as problem:
            log.warning("A decision from Slack couldn't be compared: %s", problem)
            against, notes = [], [NOT_COMPARED]
        if not against:
            await self._save(draft, "final", by, notes=notes)
            return
        draft.stage, draft.against = "asking", tuple(against)
        self._drafts.put(draft)
        await self._web.update(draft.channel, draft.message, *messages.clash(draft, self._address))

    # Saving

    async def _save(
        self,
        draft: Draft,
        status: Literal["final", "idea"],
        by: str,
        older: Literal["replace", "keep_both"] | None = None,
        notes: Sequence[str] = (),
    ) -> None:
        against = [one.record for one in draft.against if one.record in self._records] if older else []
        people = People(draft.names)
        title = _clean(draft.title, people, in_doubt=True)
        name = draft.saved_as or name_for("decision", people.out_of_id(title), self._records)
        draft.saved_as = name
        self._drafts.put(draft)
        shared = SharedDecision(
            id=name,
            title=title,
            choice=_clean(draft.choice, people),
            why=_clean(draft.why, people),
            rejected=tuple(
                RejectedOption(option=_clean(one.option, people), why=_clean(one.why, people)) for one in draft.rejected
            ),
            status=status,
            replaces=tuple(against) if older == "replace" else (),
            conflicts_with=tuple(against) if older == "keep_both" else (),
            decided_at=datetime.now(UTC),
            meeting_id=None,
        )
        thread = await self._web.link_to(draft.channel, draft.thread)
        record = DecisionRecord(
            shared=shared, private=PrivateDecision(owner=None, confirmed_by=by, moment=None, thread=thread)
        )
        try:
            await self._write(record)
            for one in against:
                before = self._records[one].shared
                if older == "replace":
                    changes: dict[str, Any] = {"status": "replaced", "replaced_by": name}
                else:
                    changes = {"conflicts_with": tuple(dict.fromkeys((*before.conflicts_with, name)))}
                await self._write(self._records[one].model_copy(update={"shared": before.model_copy(update=changes)}))
        except SaveFailed as problem:
            log.warning("A decision from Slack wasn't saved: %s", problem)
            draft.stage = "asking" if older else "waiting"
            self._drafts.put(draft)
            shown = messages.clash(draft, self._address) if older else messages.draft(draft, CANT_SAVE)
            await self._web.update(draft.channel, draft.message, *shown)
            return
        draft.stage = "done"
        self._drafts.put(draft)
        if older == "replace":
            notes = [*notes, "It replaces " + ", ".join(self._records[one].shared.title for one in against) + "."]
        elif older == "keep_both":
            notes = [*notes, "Both are kept, and each says it goes against the other."]
        await self._web.update(draft.channel, draft.message, *messages.saved(shared, by, self._address, notes))

    async def _write(self, record: DecisionRecord) -> None:
        """Hand the record to the hub, and wait until it has saved it."""
        saved = asyncio.get_running_loop().create_future()
        self._waiting.setdefault(record.shared.id, []).append(saved)
        self._bus.publish(RecordWritten(record=record))
        try:
            await asyncio.wait_for(saved, self._settings.save_seconds)
        except TimeoutError:
            raise SaveFailed(f"{record.shared.id} wasn't saved in {self._settings.save_seconds:.0f} seconds") from None

    def _shared(self) -> dict[str, SharedDecision]:
        return {name: one.shared for name, one in self._records.items()}


def _first(names: Mapping[str, list[str]], user: object) -> str:
    found = names.get(str(user)) or []
    return found[0] if found else "Somebody"


def _clean(text: str, people: People, *, in_doubt: bool = False) -> str:
    """A text for the shared half: one line, without anybody's name."""
    text = people.out_of(tidy(text), in_doubt=in_doubt)
    return text[:1].upper() + text[1:]


def _draft(found: Save, channel: str, thread: str, message: str, names: Mapping[str, list[str]]) -> Draft:
    return Draft(
        id=uuid4().hex[:12],
        channel=channel,
        thread=thread,
        message=message,
        made_at=datetime.now(UTC),
        title=found.title,
        choice=found.choice,
        why=found.why,
        rejected=found.rejected,
        names=tuple(dict.fromkeys(name for all_names in names.values() for name in all_names)),
    )
