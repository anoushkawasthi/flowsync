"""Answers a question from the team's own records, in two sentences that can be spoken while they're still coming in.

- `material.py`: the records, the board and the talk, as Claude gets them
- `reply.py`: reads the reply while it comes in, and gives out only what's checked
- `write.py`: asks Claude, by the job `answer`
"""

from .write import Answered, Asked, write_answer

__all__ = ["Answered", "Asked", "write_answer"]
