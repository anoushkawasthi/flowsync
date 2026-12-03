"""Counts what the agent got right and wrong in a meeting that people have labelled.

- `sheet.py`: the spreadsheet a person fills in, written and read
- `settle.py`: compares two filled-in copies and makes the settled one
- `held.py`: what the program saved of a meeting, as far as it's the agent's own doing
- `match.py`: which label and which card are about the same lines of talk
- `count.py`: the numbers of one meeting, and the pairs they come from
- `halves.py`: which meetings are set aside
- `runs.py`: saved runs
- `table.py`: the tables that are printed
- `again.py`: plays a meeting's talk through the program once more
- `folder.py`: where all of this is kept

`buildberry label` makes the spreadsheet and `buildberry score` prints the numbers. Everything is in the folder `scores`
of the private data, because the spreadsheets hold what people said.
"""
