"""What each step does to the board, and who may do what."""

from typing import Any

import pytest

from buildberry.contracts.decision import SharedDecision
from buildberry.contracts.replay import Replay, StepRefused
from buildberry.contracts.steps import (
    AddCard,
    Author,
    Card,
    CardChanges,
    ChangeCard,
    LinkCards,
    Place,
    Step,
    StepAction,
    Undo,
    Withdraw,
)

AGENT = Author(kind="agent")
PERSON = Author(kind="person", name="Asha")


def record(status: str = "final") -> SharedDecision:
    return SharedDecision.model_validate(
        {
            "id": "decision-old",
            "title": "Old",
            "choice": "Old.",
            "why": "",
            "status": status,
            "replaced_by": "decision-new" if status == "replaced" else None,
            "decided_at": "2026-11-30T15:00:00+05:30",
            "meeting_id": None,
        }
    )


RECORDS = {"decision-old": record()}


class Table:
    """A board under test. Every step is checked and then played, as the hub does."""

    def __init__(self) -> None:
        self.replay = Replay()

    def do(self, action: StepAction, author: Author = AGENT, lines: tuple[str, ...] = ()) -> None:
        self.replay.check(action, author, RECORDS)
        number = self.replay.next_number
        self.replay.apply(Step(number=number, at=number * 100, author=author, lines=lines, action=action))

    def card(self, name: str = "card-a") -> Card:
        return next(card for card in self.replay.board.cards if card.id == name)

    def refuses(self, because: str, action: StepAction, author: Author = AGENT) -> None:
        before = self.replay.board
        with pytest.raises(StepRefused) as refused:
            self.do(action, author)
        assert refused.value.because == because
        assert self.replay.board == before


@pytest.fixture
def table() -> Table:
    table = Table()
    table.do(AddCard(card="card-a", kind="idea", text="A"), lines=("line-1",))
    table.do(AddCard(card="card-b", kind="job", text="B", parent="card-a"), lines=("line-2",))
    table.do(LinkCards(link="link-ab", kind="supports", source="card-a", target="card-b"))
    return table


def change(card: str = "card-a", **changes: Any) -> ChangeCard:
    return ChangeCard(card=card, changes=CardChanges(**changes))


def test_add(table: Table) -> None:
    assert table.card().status is None
    assert table.card("card-b").status == "open"
    assert table.card().lines == ("line-1",)
    assert not table.card().locked


def test_change_touches_only_the_named_fields(table: Table) -> None:
    table.do(change("card-b", owner="Kabir"), lines=("line-3",))
    table.do(change("card-b", text="B2"))
    card = table.card("card-b")
    assert (card.text, card.owner, card.parent, card.lines) == ("B2", "Kabir", "card-a", ("line-2", "line-3"))
    table.do(change("card-b", owner=None))
    assert table.card("card-b").owner is None


def test_withdrawing_keeps_the_card(table: Table) -> None:
    table.do(Withdraw(target="card-a", why="No"))
    table.do(Withdraw(target="link-ab", why="No"))
    assert table.card().withdrawn == "No"
    assert table.replay.board.links[0].withdrawn == "No"
    table.refuses("changed_since", Withdraw(target="card-a", why="Again"))


def test_steps_come_out_with_what_they_touched(table: Table) -> None:
    step = Step(number=4, at=400, author=AGENT, action=change("card-b", text="B2"))
    touched = table.replay.apply(step)
    assert [card.text for card in touched.cards] == ["B2"]
    assert touched.links == ()


def test_steps_can_be_tried_on_a_copy(table: Table) -> None:
    before = table.replay.board
    tried = table.replay.copy()
    tried.apply(Step(number=4, at=400, author=AGENT, action=change(text="A2")))
    tried.apply(Step(number=5, at=400, author=AGENT, action=Undo(step=1)))
    assert table.replay.board == before
    assert tried.board.last_step == 5


@pytest.mark.parametrize(
    ("because", "action"),
    [
        ("not_found", change("card-x", text="X")),
        ("not_found", AddCard(card="card-c", kind="idea", text="C", parent="card-x")),
        ("not_found", AddCard(card="card-c", kind="idea", text="C", record="decision-x")),
        ("not_found", change("card-a", record="decision-x")),
        ("not_found", LinkCards(link="link-x", kind="answers", source="card-a", target="card-x")),
        ("not_found", Withdraw(target="link-x", why="No")),
        ("not_found", Undo(step=9)),
        ("already_there", AddCard(card="card-a", kind="idea", text="A again")),
        ("already_there", LinkCards(link="link-ab", kind="answers", source="card-b", target="card-a")),
        ("not_valid", change("card-a", parent="card-b")),
        ("not_valid", change("card-a", parent="card-a")),
        ("not_valid", change("card-a", status="done")),
        ("not_valid", LinkCards(link="link-x", kind="answers", source="card-a", target="card-a")),
    ],
)
@pytest.mark.parametrize("author", [AGENT, PERSON])
def test_a_step_that_does_not_fit_changes_nothing(
    table: Table, because: str, action: StepAction, author: Author
) -> None:
    table.refuses(because, action, author)


def test_steps_are_numbered_without_gaps(table: Table) -> None:
    with pytest.raises(StepRefused):
        table.replay.apply(Step(number=9, at=0, author=AGENT, action=change(text="A2")))


# Undo


def test_undo_a_change(table: Table) -> None:
    table.do(change(text="A2", owner="Kabir"))
    table.do(Undo(step=4))
    assert (table.card().text, table.card().owner) == ("A", None)
    table.refuses("changed_since", Undo(step=4))


def test_undo_an_undo(table: Table) -> None:
    table.do(change(text="A2"))
    table.do(Undo(step=4))
    table.do(Undo(step=5))
    assert table.card().text == "A2"


def test_undo_add_link_and_withdraw(table: Table) -> None:
    table.do(Undo(step=3))
    assert table.replay.board.links[0].withdrawn == "Undone"
    table.do(Undo(step=2))
    assert table.card("card-b").withdrawn == "Undone"
    table.do(Withdraw(target="card-a", why="No"))
    table.do(Undo(step=6))
    assert table.card().withdrawn is None


def test_a_later_change_to_the_same_field_comes_first(table: Table) -> None:
    table.do(change(text="A2"))
    table.do(change(text="A3"))
    table.do(change(owner="Kabir"))
    table.refuses("changed_since", Undo(step=4))
    table.do(Undo(step=5))
    table.do(Undo(step=4))
    assert (table.card().text, table.card().owner) == ("A", "Kabir")


def test_undo_settling_a_card(table: Table) -> None:
    table.do(change(kind="decision"), PERSON)
    assert (table.card().kind, table.card().status) == ("decision", "final")
    table.do(Undo(step=4), PERSON)
    assert (table.card().kind, table.card().status) == ("idea", None)


def test_undo_cannot_put_a_card_under_itself(table: Table) -> None:
    table.do(change("card-b", parent=None))
    table.do(change("card-a", parent="card-b"))
    table.refuses("not_valid", Undo(step=4))


# Only a person settles


@pytest.mark.parametrize(
    "action",
    [
        change(kind="decision"),
        change(kind="decision", status="final"),
        change(status="final"),
        change(status="replaced"),
        AddCard(card="card-c", kind="decision", text="C"),
        LinkCards(link="link-x", kind="replaces", source="card-a", target="card-b"),
        change(place=Place(x=1, y=2)),
    ],
)
def test_the_agent_cannot_settle_replace_or_move(table: Table, action: StepAction) -> None:
    table.refuses("not_allowed", action)


def test_the_agent_can_show_an_earlier_decision(table: Table) -> None:
    table.do(AddCard(card="card-old", kind="decision", text="Old", record="decision-old"))
    assert table.card("card-old").status == "final"
    with pytest.raises(StepRefused):
        table.replay.check(
            AddCard(card="card-old-2", kind="decision", text="Old", record="decision-old"),
            AGENT,
            {"decision-old": record("replaced")},
        )


@pytest.fixture
def with_old(table: Table) -> Table:
    """The agent has put up the card of an earlier, final decision."""
    table.do(AddCard(card="card-old", kind="decision", text="Old", record="decision-old"))
    return table


@pytest.mark.parametrize(
    "changes",
    [
        {"text": "Something else"},
        {"kind": "idea"},
        {"text": "Something else", "status": "needs_another_look"},
        # With another record, or none, the next step could change the text.
        {"record": None},
    ],
)
def test_the_agent_cannot_rewrite_a_final_decision(with_old: Table, changes: dict[str, Any]) -> None:
    with_old.refuses("not_allowed", change("card-old", **changes))
    with_old.do(change("card-old", **changes), PERSON)


def test_the_agent_cannot_rewrite_a_final_decision_by_undoing(table: Table) -> None:
    table.do(AddCard(card="card-old", kind="idea", text="Old"))
    table.do(change("card-old", text="Old, in other words"))
    table.do(change("card-old", record="decision-old"))
    table.replay.apply(Step(number=7, at=700, author=AGENT, action=change("card-old", kind="decision")))
    table.refuses("not_allowed", Undo(step=5))
    table.refuses("not_allowed", Undo(step=6))


def test_the_agent_can_question_a_final_decision_and_take_its_own_card_away(with_old: Table) -> None:
    with_old.do(change("card-old", status="needs_another_look"))
    with_old.refuses("not_allowed", change("card-old", text="Something else"))
    with_old.do(Withdraw(target="card-old", why="It's about something else"))
    assert with_old.card("card-old").withdrawn


# Locked cards


def test_a_card_a_person_edited_is_locked(table: Table) -> None:
    table.do(change(text="A, as Asha wrote it"), PERSON)
    assert table.card().locked
    table.refuses("locked", change(text="A2"))
    table.refuses("locked", Withdraw(target="card-a", why="No"))
    table.refuses("locked", Undo(step=1))
    table.refuses("locked", Undo(step=4))
    table.do(change(text="A, again"), PERSON)
    table.do(change("card-b", text="B2"))


def test_a_persons_own_card_is_locked_and_moving_one_locks_nothing(table: Table) -> None:
    table.do(AddCard(card="card-c", kind="idea", text="C"), PERSON)
    assert table.card("card-c").locked
    table.do(change(place=Place(x=1, y=2)), PERSON)
    assert not table.card().locked
    table.refuses("locked", Undo(step=5))


def test_the_agent_can_still_link_a_locked_card_and_give_it_its_record(table: Table) -> None:
    table.do(change(kind="decision"), PERSON)
    table.do(LinkCards(link="link-x", kind="depends_on", source="card-a", target="card-b"))
    table.do(change(record="decision-old"))
    assert table.card().record == "decision-old"
    table.refuses("locked", change(record=None))


def test_the_agent_cannot_withdraw_a_persons_link(table: Table) -> None:
    table.do(LinkCards(link="link-x", kind="depends_on", source="card-a", target="card-b"), PERSON)
    table.refuses("locked", Withdraw(target="link-x", why="No"))
