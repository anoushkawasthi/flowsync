"""The shared patterns: everything that one part of the product hands to another.

- `decision.py`: the decision record
- `steps.py`: the board and the steps that build it, played by `replay.py`
- `events.py`: between the program and the pages that show the board
- `call.py`: between a page and the program, to bring the agent into a Google Meet call
- `sound.py`: between the program and the meeting's microphone and speaker
- `pr_check.py`: into and out of the pull request check
- `inside.py`: between parts of the program, and never outside it

These models are the source. After changing one, run `uv run buildberry contracts`.
"""
