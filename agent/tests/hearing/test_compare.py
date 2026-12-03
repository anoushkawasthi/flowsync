"""What `compare-hearing` takes as really said."""

from pathlib import Path

import pytest

from buildberry.commands.compare_hearing import _said
from buildberry.hearing.dialogue import sound_of
from buildberry.hearing.score import Said


def test_the_text_of_a_recording_is_next_to_it(tmp_path: Path) -> None:
    (tmp_path / "team.txt").write_text("Asha: Sessions Postgres mein.\n\nKabir: Reason: ek server kam.\nAsha: Done.\n")
    said, typed = _said(tmp_path / "team.ogg")
    assert said == [
        Said("Asha", "Sessions Postgres mein."),
        Said("Kabir", "Reason: ek server kam."),
        Said("Asha", "Done."),
    ]
    assert typed == ("Asha", "Kabir")


def test_without_its_text_it_says_where_that_belongs(tmp_path: Path) -> None:
    with pytest.raises(SystemExit, match=r"team\.txt"):
        _said(tmp_path / "team.ogg")


def test_the_dialogue_has_its_text_and_times() -> None:
    said, typed = _said(sound_of("corrected"))
    assert all(one.times for one in said)
    assert "Docker Compose" in typed
