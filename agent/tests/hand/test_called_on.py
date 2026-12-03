"""Which words to the agent call on its raised hand."""

import pytest

from buildberry.hand.called_on import about_the_hand


@pytest.mark.parametrize(
    "words", ["", "bolo", "Haan, bolo.", "Yes?", "kya hua?", "kuch kehna hai?", "What is it?", "Go ahead.", "kyun?"]
)
def test_they_call_on_it(words: str) -> None:
    assert about_the_hand(words) == "call_on"


@pytest.mark.parametrize("words", ["abhi nahi", "Not now.", "baad mein", "rehne do", "Nahi, haath neeche karo.", "no"])
def test_they_send_it_down(words: str) -> None:
    assert about_the_hand(words) == "dismiss"


@pytest.mark.parametrize(
    "words",
    [
        "Redis kyun reject kiya tha?",
        "yeh note kar lo",
        "humne kya decide kiya?",
        "yeh final hai",
        "Redis nahi",
        "ruko",
        "abhi nahi, pehle REST final karo",
    ],
)
def test_theyre_about_something_else(words: str) -> None:
    assert about_the_hand(words) is None
