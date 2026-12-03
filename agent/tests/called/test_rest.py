"""What the notes still read of lines that have something for the agent."""

from buildberry.brand import brand
from buildberry.called.rest import Rest
from buildberry.contracts.events import Line

NAME = brand().agent.name


def line(text: str, at: int, settled: bool = True) -> Line:
    text = text.replace("{agent}", NAME)
    start = at * 1000
    return Line(id=f"line-{at}", speaker="speaker-1", text=text, start=start, end=start + 900, settled=settled)


def test_each_word_is_read_by_one_of_them() -> None:
    rest = Rest()
    both = line("Haan, final. {agent}, note kar lo, CI Meera dekhegi.", 10)
    assert not rest.hear(both)
    assert rest.of(both).text == "Haan, final."
    talk = line("Aaj {agent} bahut slow hai.", 20)
    assert not rest.hear(talk)
    assert rest.of(talk) == talk


def test_an_order_over_two_lines_is_wholly_for_the_agent() -> None:
    rest = Rest()
    assert rest.hear(line("{agent}, note kar lo", 10))
    assert not rest.hear(line("CI pipeline", 12, settled=False))
    rest.reach(14_000)
    assert rest.hear(line("CI pipeline Meera dekhegi.", 12))
    assert rest.hear(line("CI pipeline Meera dekhegi.", 12)), "the same line again"
    assert not rest.hear(line("Aur docs Rohan.", 15))


def test_the_line_after_the_ask_button_is_for_the_agent() -> None:
    rest = Rest()
    rest.press(10_000)
    assert rest.hear(line("Redis kyun reject kiya tha?", 12))
    assert not rest.hear(line("Redis kyun reject kiya tha?", 16))
