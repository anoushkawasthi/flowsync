"""Which card gets which picture of the shared screen, what's saved, and what's left in memory."""

from pathlib import Path

from buildberry.contracts.events import EndMeeting
from buildberry.screens.saved import picture_file, screens_of

from .conftest import Program


def pictures_on_disk(data: Path) -> list[Path]:
    folder = data / "screens"
    return sorted(path for path in folder.glob("screen-*")) if folder.exists() else []


async def test_a_card_gets_the_screen_from_when_its_words_were_said(program: Program, data: Path) -> None:
    meeting = await program.start()
    await program.screen(10_000, shade=40)
    said = await program.say(1, 12_000, 15_000)
    await program.screen(18_000, shade=200)  # the screen changed before the card came
    card = await program.card("job", said, at=21_000)

    [shown] = program.shown
    assert shown.screen.cards == (card,)
    assert shown.screen.at == 10_000
    assert (shown.screen.width, shown.screen.height) == (160, 90)
    assert screens_of(meeting.id) == [shown.screen]
    found = picture_file(shown.screen.id)
    assert found is not None and found[1] == "image/jpeg"
    assert pictures_on_disk(data) == [found[0]]


async def test_two_cards_share_one_picture_saved_once(program: Program, data: Path) -> None:
    meeting = await program.start()
    await program.screen(10_000)
    said = await program.say(1, 11_000, 14_000)
    job = await program.card("job", said, at=16_000)
    idea = await program.card("idea", said, at=17_000)

    first, second = program.shown
    assert first.screen.id == second.screen.id
    assert first.screen.cards == (job,)
    assert second.screen.cards == (job, idea)  # the same ID again, which takes the place of the first
    assert screens_of(meeting.id) == [second.screen]
    assert len(pictures_on_disk(data)) == 1


async def test_nothing_is_saved_without_a_card_and_nothing_stays_in_memory(program: Program, data: Path) -> None:
    await program.start()
    await program.screen(10_000)
    await program.screen(20_000, shade=200)
    await program.say(1, 21_000, 23_000)
    assert program.screens.in_memory == 2

    await program.publish(EndMeeting(request="end"))
    await program.reach(30_000)
    for _ in range(20):
        await program.publish()
    assert program.engine.snapshot().meeting is not None
    assert program.engine.snapshot().meeting.length is not None  # type: ignore[union-attr]
    assert program.screens.in_memory == 0
    assert program.shown == []
    assert pictures_on_disk(data) == []


async def test_old_pictures_leave_memory(program: Program) -> None:
    await program.start()
    await program.screen(10_000)
    await program.screen(20_000)
    await program.reach(20_000 + 181_000)
    assert program.screens.in_memory == 1  # only the one that's still on the screen
    await program.stopped(202_000)
    await program.reach(202_000 + 181_000)
    assert program.screens.in_memory == 0


async def test_none_before_the_sharing_began_or_after_it_ended(program: Program) -> None:
    await program.start()
    before = await program.say(1, 4_000, 6_000)
    await program.screen(10_000)
    await program.stopped(30_000)
    after = await program.say(2, 32_000, 35_000)
    await program.card("job", before, at=36_000)
    await program.card("decision", after, at=37_000)
    assert program.shown == []

    during = await program.say(3, 20_000, 22_000)
    card = await program.card("job", during, at=38_000)
    [shown] = program.shown
    assert shown.screen.cards == (card,)


async def test_a_screen_nobody_has_heard_of_for_a_while_counts_as_no_longer_shared(program: Program) -> None:
    await program.start()
    await program.screen(10_000)
    await program.still(35_000)
    kept = await program.say(1, 60_000, 62_000)  # 25 s after the last word from the add-on
    gone = await program.say(2, 70_000, 72_000)  # 35 s after it
    await program.card("job", gone, at=73_000)
    assert program.shown == []
    await program.card("job", kept, at=74_000)
    assert len(program.shown) == 1


async def test_only_jobs_ideas_and_decisions_get_a_picture(program: Program) -> None:
    await program.start()
    await program.screen(10_000)
    said = await program.say(1, 11_000, 13_000)
    for kind in ("question", "option", "reason"):
        await program.card(kind, said, at=14_000)  # type: ignore[arg-type]
    assert program.shown == []
    for kind in ("job", "idea", "decision"):
        await program.card(kind, said, at=15_000)  # type: ignore[arg-type]
    assert [one.screen.cards for one in program.shown][-1] == ("card-4", "card-5", "card-6")


async def test_an_idea_that_becomes_a_decision_keeps_its_picture(program: Program) -> None:
    meeting = await program.start()
    await program.screen(10_000)
    said = await program.say(1, 11_000, 13_000)
    idea = await program.card("idea", said, at=14_000)
    await program.screen(20_000, shade=200)
    await program.change(idea, "decision")
    [shown] = program.shown
    assert screens_of(meeting.id) == [shown.screen]
    assert shown.screen.cards == (idea,)


async def test_an_option_that_becomes_a_decision_gets_one(program: Program) -> None:
    await program.start()
    await program.screen(10_000)
    said = await program.say(1, 11_000, 13_000)
    option = await program.card("option", said, at=14_000)
    assert program.shown == []
    await program.change(option, "decision")
    [shown] = program.shown
    assert shown.screen.cards == (option,)


async def test_only_in_a_google_meet_meeting(program: Program, data: Path) -> None:
    await program.start("table")
    await program.screen(10_000)
    said = await program.say(1, 11_000, 13_000)
    await program.card("job", said, at=14_000)
    assert program.screens.in_memory == 0
    assert program.shown == []
