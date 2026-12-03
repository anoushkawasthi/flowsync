"""Turns the talk into cards on the board, asks "final, or just an idea?", and writes the decision records.

- `part.py`: the part that runs during `buildberry start`
- `follow.py`: when something is done, and what the board looks like meanwhile
- `talk.py`: from new lines of talk to steps and questions, by the job `notes`
- `record.py`: from a decision that a person settled to its record, by the job `record`
- `names.py`: takes people's names out of a record, also for `publish`
- `words.py`: IDs for new cards, lines as Claude gets them, and finding a word in text
- `dialogue.py`: plays the test dialogue through all of it and compares what came out with the right answers

Claude only ever proposes. The hub makes the steps, and what it may not do is refused there. Only a person's answer
makes something final. What's final already gets no second card and isn't asked about again.
"""
