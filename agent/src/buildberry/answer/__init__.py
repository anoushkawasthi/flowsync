"""Answers what's said to the agent, in two sentences that can be spoken while they're still coming in.

What the team decided comes only from its records, the board and the talk. A fact that can have changed, such as a
version, is looked up on the web. How the project is going and who has which job is looked up in the project itself. A
summary of the meeting may have four sentences.

- `material.py`: the records, the board and the talk, as Claude gets them
- `reply.py`: reads the reply while it comes in, and gives out only what's checked
- `write.py`: asks Claude, by the job `answer`
- `look_up.py`: finds a public fact on the web, by the job `look_up`
- `project.py`: looks at GitHub and at the jobs of all meetings, and says what's there, by the job `project`
"""

from .look_up import LookedUp
from .project import Lookups, open_lookups
from .write import Answered, Asked, write_answer

__all__ = ["Answered", "Asked", "LookedUp", "Lookups", "open_lookups", "write_answer"]
