"""The numbers that `compare-hearing` prints."""

import pytest

from buildberry.contracts.events import Line
from buildberry.hearing.score import Said, Update, by_sound, score


@pytest.mark.parametrize(
    "same",
    [("नहीं", "nahi", "nahin", "Nahi"), ("वो", "vo", "woh"), ("Postgres", "पोस्टग्रेस"), ("डेटाबेस", "database"),
     ("में", "mein"), ("ज़रूरी", "zaroori", "zaruri"), ("1,000", "thousand"), ("यूज़र्स", "users")],
)  # fmt: skip
def test_a_word_counts_as_the_same_in_hindi_script_and_in_english_letters(same: tuple[str, ...]) -> None:
    assert len({by_sound(word) for word in same}) == 1


def test_other_words_stay_apart() -> None:
    assert len({by_sound(word) for word in ("Vite", "Vercel", "hai", "hain", "nahi", "na", "mera", "Meera")}) == 8


def line(number: int, text: str, start: int, end: int, speaker: str | None, *, settled: bool = True) -> Line:
    return Line(id=f"line-{number}", speaker=speaker, text=text, start=start, end=end, settled=settled)


SAID = [Said("Asha", "Sessions Postgres mein, Redis nahi."), Said("Kabir", "Vite ya Vercel?")]


def test_it_counts_what_was_heard_right() -> None:
    updates = [
        Update(1500, line(1, "Sessions", 0, 500, "speaker-a", settled=False)),
        Update(3000, line(1, "Sessions Postgres mein", 0, 2000, "speaker-a")),
        Update(4000, line(2, "Redis nahin.", 2000, 3000, "speaker-b")),
        Update(6000, line(3, "Vercel ya Vercel?", 4000, 5000, "speaker-b")),
    ]
    found = score(SAID, ("Postgres", "Redis", "Vite", "Vercel"), updates)
    assert (found.all_words.right, found.all_words.of) == (7, 8)
    assert (found.technical.right, found.technical.of, found.technical.wrong) == (3, 4, ("Vite → Vercel",))
    assert (found.turning.right, found.turning.of) == (1, 1)
    assert found.speakers
    assert (found.speakers.right, found.speakers.of) == (5, 7)
    assert found.settled.half == 1000


def test_delays_count_from_when_it_was_really_said() -> None:
    """The service thinks that the line went on until 2000."""
    updates = [
        Update(1300, line(1, "Redis", 0, 1300, None, settled=False)),
        Update(2100, line(1, "Redis nahi.", 0, 2000, None)),
    ]
    found = score([Said("Asha", "Redis nahi.", (0, 900))], (), updates)
    assert found.settled.half == 1200
    twice = [*updates, Update(5000, line(2, "Vite.", 4000, 5000, None))]
    found = score([Said("Asha", "Redis nahi.", (0, 900)), Said("Asha", "Vite.", (3900, 4000))], (), twice)
    assert found.settled.half == 1100
    assert score([Said("Asha", "Redis nahi. Vite.")], (), twice).settled.half == 50


def test_without_voices_there_is_no_number_for_speakers() -> None:
    assert score(SAID, (), [Update(1000, line(1, "Sessions", 0, 500, None))]).speakers is None


def test_nothing_heard_is_all_wrong() -> None:
    found = score(SAID, ("Postgres",), [])
    assert (found.all_words.right, found.technical.right) == (0, 0)
    assert found.speakers is None
