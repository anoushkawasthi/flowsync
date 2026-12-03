"""Saves the team's decisions in their project's own repo, where its tools and its people find them.

- `shared.py`: makes the file of one decision, with nothing private in it
- `repo.py`: the settings, and a clone that nobody works in. It adds commits and never changes another file
- `publisher.py`: knows which files are still to be saved, and tries again until they are
- `part.py`: runs it

A file is `.buildberry/decisions/<id>.json` with the pattern `SharedDecision`. It's made when a decision is final, and
it stays when the decision is replaced, withdrawn or only an idea again: its `status` then says so.
"""
