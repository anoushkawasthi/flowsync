"""Raises the agent's hand when the talk goes against a decision and nobody notices. It's silent until it's called on.

- `part.py`: the part that runs during `buildberry start`
- `watch.py`: follows the meeting, and decides when the hand goes up and down
- `look.py`: the second look before it goes up, by the job `hand`, and the sentence it would say
- `called_on.py`: the spoken words that call on it or send it down
- `saved.py`: what became of every hand
- `play.py`: plays made-up meetings through it, to see when it goes up

The first look is the `judge`'s: it compares the talk with every final decision, and what it isn't sure of counts too.
Then the team gets a few seconds to notice by itself. The second look reads what was said meanwhile, and only a quote
from the record and one from the talk let the hand go up. Much later, and at most once an hour, it also goes up for a
decision without an owner or a question that was left open.

Its sentence is ready before it goes up. When somebody calls on it, the sentence goes out as an `AnswerPiece` and an
`AnswerGiven`, so it's shown and spoken like every other answer.
"""
