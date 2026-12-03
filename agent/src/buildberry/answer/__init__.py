"""Answers what's said to the agent, in two sentences that can be spoken while they're still coming in.

What the team decided comes only from its records, the board and the talk. A fact that can have changed, such as a
version, is looked up on the web. A summary of the meeting may have four sentences.

- `material.py`: the records, the board and the talk, as Claude gets them
- `reply.py`: reads the reply while it comes in, and gives out only what's checked
- `write.py`: asks Claude, by the job `answer`
- `look_up.py`: finds a public fact on the web, by the job `look_up`
"""

from .look_up import LookedUp
from .material import open_jobs
from .write import Answered, Asked, write_answer

__all__ = ["Answered", "Asked", "LookedUp", "open_jobs", "write_answer"]
