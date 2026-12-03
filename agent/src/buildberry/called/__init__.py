"""Knows when the agent is spoken to, and does what's asked: it answers, carries out an order, or stops speaking.

- `part.py`: the part that runs during `buildberry start`
- `name.py`: whether a line speaks to the agent, and which of its words do
- `calls.py`: the same over several lines, with the Ask button and with questions that follow an answer
- `agent.py`: takes the calls one after another, and stops an answer that's being spoken
- `orders.py`: from an order to steps on the board, by the job `orders`
- `rest.py`: which words of the talk are left when those for the agent are taken out
- `dialogue.py`: plays the test dialogue through all of it

Its answers come from `answer`. The words that `name.py` takes are for the agent alone, and the notes read the rest, so
an order is carried out once.

**For the voice.** An answer goes out as `AnswerPiece`s while it's written, and then as a whole as `AnswerGiven`. Each
piece may be spoken at once. `StopSpeaking` means: be silent now. It's published as soon as somebody says so, before the
line has ended. The voice says `AgentChanged` with `speaking` while it speaks and `listening` when it's done.
Only in between can it be stopped, and the ten seconds for asking again start when it's done.
"""
