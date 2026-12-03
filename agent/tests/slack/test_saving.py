"""A tag, the buttons, and what's saved."""

from typing import TYPE_CHECKING

from buildberry.contracts.inside import RecordWritten

from .conftest import ADDRESS, BOT_TOKEN, CHANNEL, LINK, ME, THREAD, decided, to_save

if TYPE_CHECKING:
    from .conftest import Room

SESSIONS = "decision-sessions-in-postgres"


async def test_a_tag_shows_the_decision_and_saves_nothing_before_a_press(room: "Room") -> None:
    buttons = await room.tagged()
    first, *_ = room.slack.called("chat.postMessage")
    assert first["channel"] == CHANNEL and first["thread_ts"] == THREAD
    assert "Reading the thread" in first["text"]
    assert set(buttons) == {"final", "idea", "not_right"}
    assert "Sessions in Postgres" in room.slack.text
    assert "Nothing is saved until somebody presses a button." in room.slack.text
    await room.quiet()
    assert room.records == {}
    assert room.written() == []


async def test_final_saves_it_with_the_thread_and_whoever_pressed(room: "Room") -> None:
    buttons = await room.tagged()
    room.slack.press("final", buttons["final"], user="U0KABIR")
    await room.until(lambda: SESSIONS in room.records)
    record = room.records[SESSIONS]
    assert record.shared.status == "final"
    assert record.shared.meeting_id is None
    assert record.private.moment is None
    assert record.private.confirmed_by == "Kabir"
    assert record.private.thread == LINK
    await room.until(lambda: "Saved as final" in room.slack.last[0])
    assert f"<{ADDRESS}/decision?id={SESSIONS}|Sessions in Postgres>" in room.slack.text
    assert "Kabir" in room.slack.text


async def test_two_presses_save_once(room: "Room") -> None:
    buttons = await room.tagged()
    room.slack.press("final", buttons["final"])
    room.slack.press("final", buttons["final"], user="U0MEERA")
    room.slack.press("idea", buttons["idea"])
    await room.until(lambda: "Saved as" in room.slack.last[0])
    await room.quiet()
    assert len(room.written()) == 1
    assert list(room.records) == [SESSIONS]
    assert room.records[SESSIONS].shared.status == "final"
    await room.until(lambda: len(room.slack.told) == 2)
    assert {user for user, _ in room.slack.told} == {"U0MEERA", "U0KABIR"}
    assert all("changed nothing" in text for _, text in room.slack.told)


async def test_the_same_event_twice_is_handled_once(room: "Room") -> None:
    await room.tagged(event="Ev7")
    room.slack.tag(event="Ev7")
    await room.quiet()
    assert len(room.slack.called("chat.postMessage")) == 1
    assert len(room.claude.read) == 1


async def test_just_an_idea_is_saved_as_one_and_not_right_saves_nothing(room: "Room") -> None:
    buttons = await room.tagged(event="Ev1")
    room.slack.press("idea", buttons["idea"])
    await room.until(lambda: SESSIONS in room.records)
    assert room.records[SESSIONS].shared.status == "idea"
    room.claude.thread = to_save("Logs for a week", "Logs are kept for a week.")
    buttons = await room.tagged(event="Ev2")
    room.slack.press("not_right", buttons["not_right"])
    await room.until(lambda: "Not saved" in room.slack.last[0])
    assert "Kabir said it isn't right" in room.slack.text
    assert list(room.records) == [SESSIONS]


async def test_names_are_taken_out_of_the_shared_half_and_the_id(room: "Room") -> None:
    room.slack.messages.insert(2, {"ts": "1764763290.000250", "user": "U0MEERA", "text": "Redis is too much for us"})
    room.claude.thread = to_save(
        "Riya's sessions in Postgres",
        "Kabir runs the sessions in Postgres, as Meera asked.",
        "Riya Sharma says Redis is one more thing to run.",
        (("Redis", "Meera thinks it's too much"),),
    )
    buttons = await room.tagged()
    room.slack.press("final", buttons["final"])
    await room.until(lambda: room.records)
    ((name, record),) = room.records.items()
    for person in ("riya", "kabir", "meera", "sharma"):
        assert person not in name
        assert person not in record.shared.model_dump_json().lower()
    assert "a teammate" in record.shared.choice


async def test_a_clash_asks_and_replace_replaces_the_older_one(room: "Room") -> None:
    room.bus.publish(RecordWritten(record=decided("Sessions in Redis")))
    await room.until(lambda: "decision-sessions-in-redis" in room.records)
    room.claude.clash = _against("decision-sessions-in-redis")
    buttons = await room.tagged()
    room.slack.press("final", buttons["final"])
    await room.until(lambda: "replace" in room.slack.buttons)
    assert "This goes against an older decision" in room.slack.text
    assert "Sessions in Redis" in room.slack.text
    room.slack.press("replace", room.slack.buttons["replace"], user="U0MEERA")
    await room.until(lambda: room.records["decision-sessions-in-redis"].shared.status == "replaced")
    new, old = room.records[SESSIONS], room.records["decision-sessions-in-redis"]
    assert new.shared.replaces == ("decision-sessions-in-redis",)
    assert old.shared.replaced_by == SESSIONS
    assert new.private.confirmed_by == "Meera Iyer"


async def test_keep_both_says_so_on_each(room: "Room") -> None:
    room.bus.publish(RecordWritten(record=decided("Sessions in Redis")))
    await room.until(lambda: room.records)
    room.claude.clash = _against("decision-sessions-in-redis")
    buttons = await room.tagged()
    room.slack.press("final", buttons["final"])
    await room.until(lambda: "keep_both" in room.slack.buttons)
    room.slack.press("keep_both", room.slack.buttons["keep_both"])
    await room.until(lambda: room.records["decision-sessions-in-redis"].shared.conflicts_with)
    assert room.records[SESSIONS].shared.conflicts_with == ("decision-sessions-in-redis",)
    assert room.records["decision-sessions-in-redis"].shared.conflicts_with == (SESSIONS,)
    assert room.records["decision-sessions-in-redis"].shared.status == "final"


async def test_cancel_saves_nothing(room: "Room") -> None:
    room.bus.publish(RecordWritten(record=decided("Sessions in Redis")))
    await room.until(lambda: room.records)
    room.claude.clash = _against("decision-sessions-in-redis")
    buttons = await room.tagged()
    room.slack.press("final", buttons["final"])
    await room.until(lambda: "cancel" in room.slack.buttons)
    room.slack.press("cancel", room.slack.buttons["cancel"])
    await room.until(lambda: "Not saved" in room.slack.last[0])
    assert list(room.records) == ["decision-sessions-in-redis"]


async def test_when_comparing_fails_it_saves_and_says_so(room: "Room") -> None:
    room.bus.publish(RecordWritten(record=decided("Sessions in Redis")))
    await room.until(lambda: room.records)
    room.claude.clash = 500
    buttons = await room.tagged()
    room.slack.press("final", buttons["final"])
    await room.until(lambda: SESSIONS in room.records)
    await room.until(lambda: "Saved as final" in room.slack.last[0])
    assert "couldn't be compared" in room.slack.text


async def test_the_tokens_go_only_where_they_belong(room: "Room") -> None:
    buttons = await room.tagged()
    room.slack.press("final", buttons["final"])
    await room.until(lambda: "Saved as" in room.slack.last[0])
    for (method, _), headers in zip(room.slack.calls, room.slack.headers, strict=True):
        token = "xapp-" if method == "apps.connections.open" else BOT_TOKEN
        assert headers["authorization"].startswith(f"Bearer {token}")
    assert all("xoxb" not in json and "xapp" not in json for json in map(str, room.claude.asked))


def _against(decision: str) -> dict[str, object]:
    reason = "One keeps sessions in Redis, the other in Postgres."
    found = {"decision": decision, "decision_words": "Redis", "said_words": "Postgres", "reason": reason, "sure": True}
    return {"against": [found]}


async def test_a_tag_outside_a_thread_reads_that_message_and_answers_under_it(room: "Room") -> None:
    alone = {"ts": "1764763320.000300", "user": "U0RIYA", "text": f"<@{ME}> save this: sessions in Postgres"}
    room.slack.messages[:] = [alone]
    room.slack.envelopes.put_nowait(
        {
            "envelope_id": "env-alone",
            "type": "events_api",
            "payload": {"event_id": "EvAlone", "event": {"type": "app_mention", "channel": CHANNEL, **alone}},
        }
    )
    await room.until(lambda: room.slack.posted and room.slack.buttons)
    (posted,) = room.slack.called("chat.postMessage")
    assert posted["thread_ts"] == alone["ts"]
    (replies,) = room.slack.called("conversations.replies")
    assert replies["ts"] == alone["ts"]
    assert room.claude.read[0]["asked"] == "save this: sessions in Postgres"


async def test_when_slack_cant_give_the_thread_it_says_to_try_again(room: "Room") -> None:
    room.slack.refuse["conversations.replies"] = "ratelimited"
    await room.tagged()
    assert "Tag me again in a minute" in room.slack.text
    assert room.claude.read == []
