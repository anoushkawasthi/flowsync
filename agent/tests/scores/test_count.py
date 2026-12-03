"""What counts as right and as wrong, each in a meeting of a few lines."""

import pytest

from buildberry.answer.write import NO_ANSWER
from buildberry.brand import brand
from buildberry.contracts.events import FinalQuestion
from buildberry.contracts.steps import AddCard, CardChanges, ChangeCard, Withdraw
from buildberry.scores.count import Counted, Numbers, count
from buildberry.scores.folder import scores_settings
from buildberry.scores.held import Held
from buildberry.scores.sheet import Called, Form, Place, SheetError, Thing

from .small import AGENT, PERSON, answer, board, card, form, hand, held, timing

TALK = ("Login?", "OTP mehenga hai.", "Password final.", "Accha.", "Chaay?", "Haan.", "Main karunga.", "Theek hai.")


def counted(of: Held, labels: Form) -> Counted:
    return count(of, labels, scores_settings())


def verdicts(one: Counted) -> list[str]:
    return [pair.verdict for pair in one.pairs]


# What was said


def test_a_card_belongs_to_a_label_by_its_lines_and_not_by_its_words() -> None:
    one = held(*TALK, cards=(card("final", 2, 3), card("job", 7)))
    labels = form(one, things=[Thing("final", 3, 1, "quite other words"), Thing("job", 7, 7)])
    result = counted(one, labels)
    assert (result.numbers.finals, result.numbers.finals_found) == (1, 1)
    assert (result.numbers.jobs, result.numbers.jobs_found) == (1, 1)
    assert verdicts(result) == ["found", "found"]


def test_a_missed_decision_and_one_that_nobody_made() -> None:
    one = held(*TALK, cards=(card("final", 8),))
    result = counted(one, form(one, things=[Thing("final", 3, 1)]))
    assert (result.numbers.finals, result.numbers.finals_found) == (1, 0)
    assert (result.numbers.finals_on_board, result.numbers.finals_nobody_made) == (1, 1)
    assert verdicts(result) == ["MISSED", "WRONG: nobody decided it"]


def test_an_idea_called_final() -> None:
    one = held(*TALK, cards=(card("final", 2),))
    result = counted(one, form(one, things=[Thing("idea", 2, 1)]))
    assert (result.numbers.ideas, result.numbers.ideas_found, result.numbers.ideas_called_final) == (1, 0, 1)
    assert result.numbers.finals_nobody_made == 0
    assert verdicts(result) == ["WRONG: called final, and it's only an idea"]


def test_two_cards_for_one_decision_are_one_found_and_none_made_up() -> None:
    one = held(*TALK, cards=(card("final", 1, 2, 3), card("final", 3)))
    result = counted(one, form(one, things=[Thing("final", 3, 1)]))
    assert (result.numbers.finals_found, result.numbers.finals_nobody_made) == (1, 0)
    assert sorted(verdicts(result)) == ["found", "the same one once more"]


def test_a_card_from_lines_close_by_is_found_and_says_so() -> None:
    one = held(*TALK, cards=(card("job", 5),))
    assert verdicts(counted(one, form(one, things=[Thing("job", 7, 7)]))) == [
        "found, but from lines close by: is it the same one?"
    ]
    assert "MISSED" in verdicts(counted(one, form(one, things=[Thing("job", 8, 8)])))


def test_asking_whether_its_final_is_enough() -> None:
    one = held(*TALK, cards=(card("idea", 3), card("final", 3, only_asked=True)))
    result = counted(one, form(one, things=[Thing("final", 3, 1)]))
    assert (result.numbers.finals_found, result.numbers.finals_on_board) == (1, 0)


# Whose doing a card is


def test_what_people_do_on_the_board_doesnt_count() -> None:
    cards = board(
        (AGENT, (1,), AddCard(card="card-a", kind="idea", text="A")),
        (AGENT, (2,), AddCard(card="card-b", kind="job", text="B")),
        (PERSON, (), AddCard(card="card-c", kind="job", text="C")),
        (PERSON, (), ChangeCard(card="card-a", changes=CardChanges(kind="decision", status="final"))),
        (PERSON, (), Withdraw(target="card-b", why="It's wrong.")),
    )
    assert [(one.card, one.kind) for one in cards] == [("card-a", "idea"), ("card-b", "job")]


def test_what_people_order_aloud_or_settle_when_asked_does() -> None:
    cards = board(
        (AGENT, (1,), AddCard(card="card-a", kind="idea", text="A")),
        (PERSON, (2,), AddCard(card="card-b", kind="job", text="B")),
        (PERSON, (1, 3), ChangeCard(card="card-a", changes=CardChanges(kind="decision", status="final"))),
        (AGENT, (4,), Withdraw(target="card-b", why="Not any more.")),
    )
    assert [(one.card, one.kind) for one in cards] == [("card-a", "final")]


def test_a_final_question_that_nobody_answered_is_kept_beside_its_idea() -> None:
    question = FinalQuestion(id="question-1", card="card-a", text="A is final.", lines=("line-3",))
    cards = board((AGENT, (1,), AddCard(card="card-a", kind="idea", text="A")), asked=(question,))
    assert [(one.kind, one.lines, one.only_asked) for one in cards] == [
        ("idea", ("line-1",), False),
        ("final", ("line-1", "line-3"), True),
    ]


# Raised hands


@pytest.mark.parametrize(
    ("raised", "place", "verdict"),
    [
        (hand(21_000, 2, 3), Place(2, 3, noticed=False), "right"),
        (hand(16_000, 2, 3), Place(2, 3, noticed=False), "TOO EARLY: line 3 wasn't over"),
        (hand(21_000, 2, 3), Place(2, 3, noticed=True), "TOO EARLY: the team noticed by itself"),
        (hand(41_000, 7), Place(2, 3, noticed=True), "WRONG: no hand was needed"),
    ],
)
def test_hands(raised: object, place: Place, verdict: str) -> None:
    one = held(*TALK, hands=[raised])
    result = counted(one, form(one, places=[place]))
    assert verdict in verdicts(result)
    numbers = result.numbers
    assert numbers.hands == numbers.hands_right + numbers.hands_wrong + numbers.hands_early == 1
    assert numbers.places_missed == 0


def test_a_missed_hand() -> None:
    one = held(*TALK)
    result = counted(one, form(one, places=[Place(2, 3, noticed=False), Place(5, 6, noticed=True)]))
    assert (result.numbers.places, result.numbers.places_missed, result.numbers.hands) == (1, 1, 0)


# Calls

NAME = brand().agent.name
WHAT, MORE = f"{NAME}, kya final hua?", f"{NAME}, aur kya?"
ASKED = (WHAT, "Accha.", "Haan.", "Chalo.", f"{NAME} accha hai.", MORE, "Hmm.", "Bas.")


def test_an_answer_nobody_wanted() -> None:
    one = held(*ASKED, answers=[answer(1, WHAT), answer(2, "accha hai.")])
    result = counted(one, form(one, calls=[Called(1, True), Called(5, False), Called(6, True)]))
    assert (result.numbers.calls, result.numbers.calls_answered, result.numbers.uncalled) == (2, 2, 0)
    assert verdicts(result)[-1] == "answered, but after line 5, which is no call: is it for this one?"
    result = counted(one, form(one, calls=[Called(1, True), Called(5, False)]))
    assert (result.numbers.calls, result.numbers.calls_answered, result.numbers.uncalled) == (1, 1, 1)
    assert result.numbers.uncalled_an_hour == 1.0
    assert "WRONG: nobody called it" in verdicts(result)


def test_a_missed_call() -> None:
    one = held(*ASKED, answers=[answer(1, WHAT)])
    result = counted(one, form(one, calls=[Called(1, True), Called(6, True)]))
    assert (result.numbers.calls, result.numbers.calls_answered) == (2, 1)
    assert verdicts(result) == ["answered", "MISSED"]


def test_saying_that_it_cant_answer_is_no_answer() -> None:
    one = held(*ASKED, answers=[answer(1, WHAT, text=NO_ANSWER)])
    result = counted(one, form(one, calls=[Called(1, True), Called(6, True)]))
    assert (result.numbers.calls, result.numbers.calls_answered, result.numbers.uncalled) == (2, 0, 0)


def test_typed_questions_and_hands_called_on_by_a_button_are_left_out() -> None:
    one = held(
        *ASKED,
        hands=[hand(21_000, 2, down=39_000, outcome="called_on")],
        answers=[answer(1, "What's open?"), answer(2, None, hand="hand-21000")],
        times={"answer-1": timing(1, 8000, 900, typed=True)},
    )
    result = counted(one, form(one, places=[Place(2, 2, noticed=False)]))
    assert (result.numbers.answers, result.numbers.uncalled, result.numbers.waits) == (0, 0, ())


def test_how_long_answers_took_to_begin() -> None:
    one = held(
        *ASKED,
        answers=[answer(1, WHAT), answer(2, MORE)],
        times={"answer-1": timing(1, 9000, 1800), "answer-2": timing(2, 34_000, 3200)},
    )
    numbers = counted(one, form(one, calls=[Called(1, True), Called(6, True)])).numbers
    assert numbers.waits == (1800, 3200)
    assert numbers.half_within == 2500


# Together


def test_nothing_to_count() -> None:
    one = held(*TALK)
    assert counted(one, form(one)).numbers == Numbers(length=3_600_000)
    assert (Numbers().half_within, Numbers().uncalled_an_hour) == (None, None)


def test_numbers_are_added() -> None:
    both = Numbers(finals=2, waits=(1,), length=10) + Numbers(finals=3, waits=(2,), length=5)
    assert both == Numbers(finals=5, waits=(1, 2), length=15)


def test_a_copy_that_isnt_settled_isnt_counted() -> None:
    one = held(*TALK)
    with pytest.raises(SheetError, match="to settle: 1"):
        counted(one, form(one, to_settle={("Talk", 3): "Asha: final. Ravi: idea."}))


def test_the_labels_of_another_meeting_arent_counted() -> None:
    with pytest.raises(SheetError, match="another one"):
        counted(held(*TALK[:3]), form(held(*TALK)))
