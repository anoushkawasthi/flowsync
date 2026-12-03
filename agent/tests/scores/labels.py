"""What two people would write about the made-up meeting in `tests/whole`, by its right answers.

The lines are numbered as they were heard. Up to line 34 that's how they're numbered in `meeting.json`, and after that
one more, because one line was heard as two.
"""

from buildberry.scores.sheet import Called, Form, Place, Thing

THINGS = [
    Thing("final", 10, 4, "ask for the location every 10 seconds"),
    Thing("final", 20, 14, "pay the driver by UPI"),
    Thing("idea", 22, 21, "split the fare"),
    Thing("job", 24, 23, "Kunal makes the booking screen"),
    Thing("job", 25, 25, "Farhan makes the demo video"),
    Thing("final", 29, 27, "cancel for free until an hour before"),
    Thing("open", 32, 31, "Render or Railway"),
    Thing("job", 40, 39, "Kunal puts the night button right"),
]
PLACES = [Place(37, 38, False, "phone numbers on the card")]
ANSWERED = (11, 12, 25, 34, 44, 47, 49)
"""Line 12 only goes on from the last answer, and line 44 calls on the hand."""


def fill_in(form: Form) -> Form:
    form.things, form.places = list(THINGS), list(PLACES)
    form.calls = [Called(line, line in ANSWERED) for line in sorted({*ANSWERED, *(call.line for call in form.calls)})]
    return form
