"""When the hand goes up, when it stays down, and what becomes of it."""

from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any

import pytest

from buildberry.contracts.decision import DecisionMoment, PrivateDecision
from buildberry.contracts.events import (
    AgentChanged,
    Answer,
    AnswerGiven,
    CallOnHand,
    DismissHand,
    EndMeeting,
    HandUp,
    SoundHealth,
)
from buildberry.contracts.inside import ClipCut, ForgetTalk, StepsProposed
from buildberry.contracts.steps import AddCard, Author, CardChanges, ChangeCard

from .conftest import PLAN, POSTGRES, SENTENCE, against, now, sessions_record, stands

if TYPE_CHECKING:
    from buildberry.contracts.events import AgentState

    from .conftest import OpenRoom, Room


def about_redis() -> Answer:
    text = "Redis ke liye ek server aur chalana padta."
    return Answer(
        id="answer-redis", question="Redis?", hand=None, text=text, records=(POSTGRES,), clip=None, voice="off", said=""
    )


NOTHING: dict[str, Any] = {"against": []}


async def test_it_goes_up_for_a_decision_of_an_earlier_meeting(room: "Room") -> None:
    hand = await room.raise_hand()
    assert (hand.reason, hand.record, hand.sentence) == ("against_a_decision", POSTGRES, SENTENCE)
    assert hand.lines == ("line-10",)
    assert room.answers == ()
    assert [(saved.hand, saved.outcome) for saved in room.saved] == [(hand, None)]


async def test_the_second_look_gets_what_was_said_since(room: "Room") -> None:
    await room.hear("Login thoda slow hai.", 5)
    await room.raise_hand()
    (looked,) = room.server.looked
    assert looked["reason"] == "against_a_decision"
    assert [line["text"] for line in looked["before"]] == ["Login thoda slow hai."]
    assert [line["text"] for line in looked["said"]] == [PLAN]
    assert [line["text"] for line in looked["since"]] == ["Theek hai, kar dunga.", "Aur deployment?"]


async def test_what_the_judge_isnt_sure_of_gets_the_second_look(room: "Room") -> None:
    room.server.judge = [against(sure=False), NOTHING]
    await room.hear(PLAN, 10)
    await room.silence(*range(13, 25, 3))
    assert room.hand is not None


async def test_a_proposal_and_the_yes_to_it_belong_together(room: "Room") -> None:
    room.server.judge = [against("daal dein kya", sure=False), against("Kar dete hain"), NOTHING]
    room.server.look = [stands(said_words="Kar dete hain")]
    await room.hear("Sessions ko Redis mein daal dein kya?", 10)
    await room.hear("Haan. Kar dete hain.", 15, "speaker-2")
    await room.silence(*range(18, 27, 2))
    assert room.hand is None, "ten seconds after the yes, not after the question"
    await room.silence(28)
    assert room.hand is not None
    assert room.hand.lines == ("line-10", "line-15")


async def test_a_yes_that_comes_after_the_second_look_counts(room: "Room") -> None:
    room.server.judge = [against("daal dein kya", sure=False), NOTHING]
    room.server.look = [now("talking"), stands(said_words="Kar dete hain")]
    await room.hear("Sessions ko Redis mein daal dein kya?", 10)
    await room.silence(18, 20)
    assert len(room.server.looked) == 1
    room.server.judge = [against("Kar dete hain"), NOTHING]
    await room.hear("Haan. Kar dete hain.", 21, "speaker-2")
    await room.silence(*range(24, 36, 2))
    assert room.hand is not None
    assert room.hand.lines == ("line-10", "line-21")


@pytest.mark.parametrize(
    ("first", "lines", "looks"),
    [(now("no_reason"), ("line-10", "line-19"), 2), (stands(said_words="daal dein kya"), ("line-10",), 1)],
)
async def test_a_yes_during_the_second_look(
    room: "Room", first: dict[str, str], lines: tuple[str, ...], looks: int
) -> None:
    room.server.judge = [against("daal dein kya", sure=False), against("Kar dete hain"), NOTHING]
    room.server.look = [first, stands(said_words="Kar dete hain")]
    await room.hear("Sessions ko Redis mein daal dein kya?", 10)
    await room.hear_during_a_look("Haan. Kar dete hain.", 19, "speaker-2")
    await room.silence(*range(22, 36, 2))
    assert room.hand is not None
    assert (room.hand.lines, len(room.server.looked)) == (lines, looks)
    assert room.saved[0].up >= 31_000, "ten seconds after the yes"


async def test_it_waits_until_the_team_had_time_to_notice(room: "Room") -> None:
    await room.plan_against_it()
    await room.hear("Aur deployment?", 16)
    assert len(room.server.looked) == 1, "two turns have passed"
    await room.silence(21)
    assert room.hand is None
    await room.silence(22)
    assert room.hand is not None


@pytest.mark.parametrize("answer", ["noticed", "no_reason"])
async def test_it_stays_down_when_the_second_look_says_so(room: "Room", answer: str) -> None:
    room.server.look = [now(answer)]
    await room.plan_against_it()
    await room.silence(*range(16, 40, 3))
    assert room.hand is None
    assert len(room.server.looked) == 1


async def test_it_looks_once_more_while_they_still_talk_about_it(room: "Room") -> None:
    room.server.look = [now("talking"), stands()]
    await room.plan_against_it()
    await room.silence(*range(16, 30, 2))
    assert len(room.server.looked) == 2
    assert room.hand is not None


async def test_talk_about_it_after_the_second_look_is_looked_at_first(room: "Room") -> None:
    room.server.look = [stands(), now("noticed")]
    await room.plan_against_it()
    await room.hear("Aur deployment?", 16)
    await room.hear("Ruko, woh toh humne mana kiya tha.", 19, "speaker-2")
    await room.silence(23, 26, 30)
    assert len(room.server.looked) == 2
    assert await room.published(HandUp) == []


@pytest.mark.parametrize(
    "reply",
    [
        stands(record_words="Memcached"),
        stands(said_words="Redis hi final hai"),
        stands(said_words="Theek hai, kar dunga"),
        stands(sentence=" "),
    ],
)
async def test_both_quotes_have_to_be_there(room: "Room", reply: dict[str, str]) -> None:
    room.server.look = [reply]
    await room.plan_against_it()
    await room.silence(*range(16, 40, 3))
    assert room.hand is None


async def test_only_one_sentence_is_kept(room: "Room") -> None:
    room.server.look = [stands(sentence="Next.js *final* tha. Aur Redis bhi nahi.")]
    assert (await room.raise_hand()).sentence == "Next.js final tha."


@pytest.mark.parametrize("reply", [400, {"nothing": "right"}])
async def test_it_stays_down_without_a_usable_reply(room: "Room", reply: Any) -> None:
    room.server.look = [reply]
    await room.plan_against_it()
    await room.silence(*range(16, 80, 3))
    assert room.hand is None
    assert len(room.server.looked) == 3


async def test_the_judge_can_fail_and_the_next_talk_is_still_compared(room: "Room") -> None:
    room.server.judge = [400]
    await room.hear(PLAN, 10)
    assert (await room.raise_hand(at=20)).lines == ("line-20",)


async def test_it_never_goes_up_while_somebody_speaks(room: "Room") -> None:
    await room.plan_against_it()
    await room.hear("Aur", 20, settled=False)
    await room.silence(23)
    assert room.hand is None
    await room.hear("Aur deployment?", 20)
    await room.silence(24)
    assert room.hand is not None


@pytest.mark.parametrize("state", ["speaking", "thinking", "not_listening"])
async def test_it_never_goes_up_while_the_agent_is_busy(room: "Room", state: "AgentState") -> None:
    await room.publish(AgentChanged(at=0, state=state))
    await room.plan_against_it()
    await room.silence(20, 25)
    assert room.hand is None
    await room.publish(AgentChanged(at=None, state="listening"))
    assert room.hand is not None


async def test_it_waits_until_all_the_sound_has_arrived(room: "Room") -> None:
    await room.publish(SoundHealth(state="catching_up", level=0, behind=4000, microphone=None))
    await room.plan_against_it()
    await room.silence(20, 25)
    assert room.hand is None
    await room.publish(SoundHealth(state="connected", level=0, behind=0, microphone=None))
    assert room.hand is not None


async def test_it_doesnt_go_up_for_something_long_past(room: "Room") -> None:
    room.server.judge = [against()]
    await room.hear(PLAN, 10)
    await room.silence(90, 95)
    assert room.hand is None


@pytest.mark.parametrize("values", [{"status": "withdrawn"}, {"status": "replaced", "replaced_by": "decision-redis"}])
async def test_it_stays_down_when_the_decision_no_longer_counts(room: "Room", values: dict[str, str]) -> None:
    await room.plan_against_it()
    await room.write(sessions_record(id="decision-redis", title="Redis", choice="Sessions are in Redis."))
    await room.write(sessions_record(**values))
    await room.silence(20, 25)
    assert room.hand is None


async def test_the_talk_that_led_to_a_decision_doesnt_go_against_it(room: "Room") -> None:
    moment = DecisionMoment(words="Postgres", speaker=None, start=12_000, end=14_000, clip=None, no_clip="no_sound")
    record = sessions_record(meeting_id="meeting-login", decided_at=sessions_record().shared.decided_at)
    await room.write(record.model_copy(update={"private": PrivateDecision(moment=moment)}))
    await room.plan_against_it(at=10)
    await room.silence(*range(16, 40, 3))
    assert room.server.looked == []
    assert (await room.raise_hand(at=50)).lines == ("line-50",)


async def test_whats_said_to_the_agent_isnt_compared(room: "Room") -> None:
    await room.hear("{agent}, Sessions ko Redis mein daal dete hain, yeh note kar lo.", 10)
    assert room.server.judged == []
    await room.hear("Accha, aur deployment?", 30)
    assert [judged["said"] for judged in room.server.judged] == ["Accha, aur deployment?"]


async def test_it_goes_down_by_itself(room: "Room") -> None:
    await room.raise_hand()
    await room.silence(70)
    assert room.hand is not None
    await room.silence(84)
    assert room.hand is None
    assert [saved.outcome for saved in room.saved] == ["ignored"]
    assert room.answers == ()


async def test_a_tap_lets_it_say_its_sentence(room: "Room") -> None:
    hand = await room.raise_hand()
    await room.publish(CallOnHand(request="tap", hand=hand.id))
    (answer,) = room.answers
    assert (answer.hand, answer.question, answer.text) == (hand.id, None, SENTENCE)
    assert answer.records == (POSTGRES,)
    assert room.hand is None
    assert [saved.outcome for saved in room.saved] == ["called_on"]


async def test_its_answer_offers_the_voice_clip(room: "Room") -> None:
    await room.publish(ClipCut(decision=POSTGRES, clip="clip-sessions", no_clip=None))
    hand = await room.raise_hand()
    await room.publish(CallOnHand(request="tap", hand=hand.id))
    assert room.answers[0].clip == "clip-sessions"


async def test_not_now(room: "Room") -> None:
    hand = await room.raise_hand()
    await room.publish(DismissHand(request="tap", hand=hand.id))
    assert (room.hand, room.answers) == (None, ())
    assert [saved.outcome for saved in room.saved] == ["dismissed"]


async def test_it_goes_down_when_they_notice_by_themselves(room: "Room") -> None:
    await room.raise_hand()
    room.server.look = [now("noticed")]
    await room.hear("Arre ruko, Redis toh mana kiya tha.", 30)
    assert room.hand is None
    assert [saved.outcome for saved in room.saved] == ["settled"]


async def test_an_answer_about_the_decision_comes_before_the_hand(room: "Room") -> None:
    await room.plan_against_it()
    await room.publish(AnswerGiven(at=17_000, answer=about_redis()))
    await room.silence(20, 25, 30)
    assert room.saved == []


async def test_an_answer_about_the_decision_lowers_the_hand(room: "Room") -> None:
    await room.raise_hand()
    await room.publish(AnswerGiven(at=30_000, answer=about_redis()))
    assert [saved.outcome for saved in room.saved] == ["settled"]
    assert len(room.answers) == 1, "its own sentence isn't said as well"


async def test_a_question_about_the_decision_isnt_a_second_reason(room: "Room") -> None:
    await room.plan_against_it()
    room.server.look = [now("noticed")]
    await room.hear("{agent}, sessions ke liye Redis kyun reject kiya tha?", 17)
    await room.silence(20, 25, 30)
    assert not any("reject" in judged["said"] for judged in room.server.judged)
    assert room.saved == []


async def test_its_hands_are_forgotten_together_with_the_talk(room: "Room") -> None:
    hand = await room.raise_hand()
    await room.publish(DismissHand(request="tap", hand=hand.id))
    await room.publish(ForgetTalk(before=datetime.now(UTC) - timedelta(days=1)))
    assert len(room.saved) == 1
    await room.publish(ForgetTalk(before=datetime.now(UTC) + timedelta(minutes=1)))
    assert room.saved == []


async def test_it_goes_up_once_for_a_decision(room: "Room") -> None:
    hand = await room.raise_hand()
    await room.publish(DismissHand(request="tap", hand=hand.id))
    await room.plan_against_it(at=60)
    await room.silence(*range(66, 90, 3))
    assert room.hand is None


def both(first: dict[str, Any], second: dict[str, Any]) -> dict[str, Any]:
    return {"against": [*first["against"], *second["against"]]}


async def test_one_sentence_raises_one_hand(room: "Room") -> None:
    """Two records say nearly the same, and one sentence goes against both."""
    await room.write(sessions_record(id="decision-logins-in-postgres"))
    room.server.judge = [both(against("Redis mein daal"), against(decision="decision-logins-in-postgres")), NOTHING]
    await room.hear(PLAN, 10)
    await room.silence(*range(14, 30, 3))
    assert room.hand is not None
    await room.publish(DismissHand(request="tap", hand=room.hand.id))
    await room.silence(*range(30, 60, 3))
    assert room.hand is None and len(room.saved) == 1


async def test_two_sentences_in_one_line_raise_two(room: "Room") -> None:
    await room.write(sessions_record(id="decision-export-as-csv"))
    export = against("Export PDF mein dete hain", "decision-export-as-csv")
    room.server.judge = [both(against(), export), NOTHING]
    await room.hear(f"{PLAN} Export PDF mein dete hain.", 10)
    room.server.look = [stands(), stands(said_words="Export PDF mein dete hain")]
    await room.silence(*range(14, 30, 3))
    assert room.hand is not None
    await room.publish(DismissHand(request="tap", hand=room.hand.id))
    await room.silence(*range(30, 60, 3))
    assert len(room.saved) == 2


async def test_three_hands_an_hour(room: "Room") -> None:
    names = [f"decision-{number}" for number in range(4)]
    for number, name in enumerate(names):
        await room.write(sessions_record(id=name))
        room.server.judge = [against(decision=name), NOTHING]
        at = 100 * (number + 1)
        await room.hear(PLAN, at)
        await room.silence(*range(at + 3, at + 90, 3))
    assert [saved.hand.record for saved in room.saved] == names[:3]
    room.server.judge = [against(decision=names[3]), NOTHING]
    await room.hear(PLAN, 4000)
    await room.silence(4008, 4014)
    assert room.hand is not None and room.hand.record == names[3]


async def test_it_goes_on_after_the_program_was_stopped(open_room: "OpenRoom") -> None:
    first = open_room()
    await first.publish(AgentChanged(at=0, state="listening"))
    hand = await first.raise_hand()
    await first.stop()
    second = open_room()
    await second.publish(AgentChanged(at=None, state="listening"))
    assert second.hand == hand
    await second.publish(CallOnHand(request="tap", hand=hand.id))
    assert second.answers[0].text == SENTENCE
    assert [saved.outcome for saved in second.saved] == ["called_on"]


async def test_the_end_of_the_meeting_lowers_it(room: "Room") -> None:
    await room.raise_hand()
    await room.publish(EndMeeting(request="end"))
    assert [saved.outcome for saved in room.saved] == ["ignored"]


# Calling on it by voice


@pytest.mark.parametrize("words", ["Yes, {agent}?", "Haan {agent}, bolo.", "{agent}.", "{agent}, kya hua?"])
async def test_a_voice_calls_on_it(room: "Room", words: str) -> None:
    hand = await room.raise_hand()
    asked = len(room.server.asked)
    await room.hear(words, 30)
    await room.silence(*range(33, 50, 3))
    assert [(answer.hand, answer.text) for answer in room.answers] == [(hand.id, SENTENCE)]
    assert len(room.server.asked) == asked, "nothing more is asked"


async def test_a_voice_sends_it_down(room: "Room") -> None:
    await room.raise_hand()
    await room.hear("{agent}, abhi nahi.", 30)
    await room.silence(*range(33, 50, 3))
    assert (room.hand, room.answers) == (None, ())
    assert [saved.outcome for saved in room.saved] == ["dismissed"]


async def test_its_name_alone_does_nothing_without_a_hand(room: "Room") -> None:
    await room.hear("Yes, {agent}?", 30)
    await room.silence(*range(33, 50, 3))
    assert room.answers == ()


# What was forgotten


async def decide(room: "Room", card: AddCard) -> None:
    await room.publish(StepsProposed(author=Author(kind="person"), lines=("line-10",), actions=(card,)))


async def test_a_question_left_open(room: "Room") -> None:
    room.server.look = [stands(record_words="Vercel", said_words="Vercel ya Lambda", sentence="Deploy kahan hoga?")]
    await room.hear("Vercel ya Lambda?", 10)
    await decide(room, AddCard(card="card-deploy", kind="question", text="Deploy on Vercel or on AWS Lambda?"))
    await room.silence(500)
    assert room.server.looked == []
    await room.silence(620)
    assert room.hand is not None
    assert (room.hand.reason, room.hand.card, room.hand.record) == ("left_open", "card-deploy", None)
    await room.publish(CallOnHand(request="tap", hand=room.hand.id))
    assert [(answer.text, answer.records) for answer in room.answers] == [("Deploy kahan hoga?", ())]


async def test_a_question_with_an_answer_isnt_open(room: "Room") -> None:
    await room.hear("Vercel ya Lambda?", 10)
    await decide(room, AddCard(card="card-deploy", kind="question", text="Deploy on Vercel or on AWS Lambda?"))
    changes = CardChanges(status="done")
    person = Author(kind="person")
    await room.publish(
        StepsProposed(author=person, lines=(), actions=(ChangeCard(card="card-deploy", changes=changes),))
    )
    await room.silence(620, 1300)
    assert room.server.looked == []


async def test_a_decision_without_an_owner_and_one_reminder_an_hour(room: "Room") -> None:
    room.server.look = [stands(said_words="Redis mein nahi")]
    await room.hear("Sessions Redis mein nahi, Postgres mein.", 10)
    cards = (
        AddCard(card="card-owned", kind="decision", text="Sessions", record=POSTGRES, owner="Asha"),
        AddCard(card="card-sessions", kind="decision", text="Sessions", record=POSTGRES),
        AddCard(card="card-deploy", kind="question", text="Redis?"),
    )
    for card in cards:
        await decide(room, card)
    await room.silence(620)
    assert room.hand is not None
    assert (room.hand.reason, room.hand.card, room.hand.record) == ("no_owner", "card-sessions", POSTGRES)
    await room.silence(700, 1400, 2000)
    assert len(room.saved) == 1


async def test_a_reminder_stays_down_when_it_was_put_off(room: "Room") -> None:
    room.server.look = [now("noticed")]
    await room.hear("Vercel ya Lambda?", 10)
    await decide(room, AddCard(card="card-deploy", kind="question", text="Deploy on Vercel or on AWS Lambda?"))
    await room.silence(*range(620, 1000, 20))
    assert room.hand is None
    assert len(room.server.looked) == 1
