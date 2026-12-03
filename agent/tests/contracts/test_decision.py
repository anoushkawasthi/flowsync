import pytest
from pydantic import ValidationError

from buildberry.contracts.decision import DecisionMoment, DecisionRecord, SharedDecision

SESSIONS = {
    "id": "decision-sessions",
    "title": "Sessions",
    "choice": "Sessions are in the database.",
    "why": "",
    "status": "final",
    "decided_at": "2026-11-30T15:00:00+05:30",
    "meeting_id": None,
}


def test_a_small_record_is_enough() -> None:
    record = DecisionRecord.model_validate({"shared": SESSIONS})
    assert record.shared.rejected == ()
    assert record.private.moment is None


def test_the_shared_half_has_no_room_for_private_things() -> None:
    private = {"owner", "confirmed_by", "moment", "speaker", "words", "clip", "clip_start"}
    assert not private & set(SharedDecision.model_fields)
    for name in private:
        with pytest.raises(ValidationError):
            SharedDecision.model_validate({**SESSIONS, name: "Asha"})


@pytest.mark.parametrize(
    "wrong",
    [
        {"status": "replaced"},
        {"replaced_by": "decision-other"},
        {"depends_on": ["decision-sessions"]},
        {"id": "Sessions in Postgres"},
        {"id": "card-sessions"},
        {"id": "decision-../../etc"},
        {"decided_at": "2026-11-30T15:00:00"},
        {"title": "  "},
    ],
)
def test_a_record_that_makes_no_sense_is_refused(wrong: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        SharedDecision.model_validate({**SESSIONS, **wrong})


def test_a_moment_has_a_clip_or_says_why_not() -> None:
    moment = {"words": "Haan, final.", "speaker": None, "start": 100, "end": 900}
    DecisionMoment.model_validate({**moment, "clip": "clip-1", "no_clip": None})
    DecisionMoment.model_validate({**moment, "clip": None, "no_clip": "deleted"})
    for clip, why in ((None, None), ("clip-1", "deleted")):
        with pytest.raises(ValidationError):
            DecisionMoment.model_validate({**moment, "clip": clip, "no_clip": why})
    with pytest.raises(ValidationError):
        DecisionMoment.model_validate({**moment, "clip": None, "clip_start": 0, "no_clip": "deleted"})


def test_a_moment_saved_without_the_start_of_its_clip_loads() -> None:
    saved = {"words": "Haan, final.", "speaker": None, "start": 100, "end": 900, "clip": "clip-1", "no_clip": None}
    assert DecisionMoment.model_validate(saved).clip_start is None
