"""Knows when the agent is spoken to, and does what's asked: it answers, carries out an order, or stops speaking.

- `part.py`: the part that runs during `buildberry start`
- `name.py`: whether a line speaks to the agent, and which of its words do
- `calls.py`: the same over several lines, with the Ask button and with questions that follow an answer
- `conversation.py`: what it publishes when a conversation with it begins and when it's over
- `agent.py`: takes the calls one after another, and stops an answer that's being spoken
- `greeting.py`: what it says to "hi" and "bye", and when it ends the meeting
- `orders.py`: from an order to steps on the board and ideas in the planning doc, by the job `orders`
- `rest.py`: which words of the talk are left for the notes
- `dialogue.py`: plays the test dialogue through all of it

Its answers come from `answer`. The words that `name.py` takes are for the agent alone, and the notes read the rest, so
an order is carried out once.

**A conversation** begins as soon as it's sure that somebody calls it, also in the middle of their sentence: by its
name, by the Ask button, or by calling on its raised hand. It's over when nobody has gone on with it for
`follow_up_seconds`, or as soon as somebody stops it. After a stop it has to be called again. In a conversation, the
same person can ask on without the name, and anybody can reply when the agent asked something back. Claude then decides
whether the words were meant for it, and is told that most of them aren't.

**Ending the meeting.** A sentence that tells it to, and says nothing else, ends the meeting once the goodbye was heard.
The words alone decide it, and only with its name, after the Ask button or typed. Whoever stops the goodbye or asks for
something else meanwhile keeps the meeting on.

**Replacing a decision.** An order can put a new decision in the place of an earlier one. The new one becomes final, and
the hub gets the clash question of `conflicts` together with its answer "replace", so the records, the board and undoing
are the same as after a tap. What's final already isn't made final a second time.

**The planning doc.** An order can put an idea into the team's planning doc, by `tracker/planning.py`. The agent says
that it's there after Google has confirmed it, and what went wrong otherwise. The idea's ID is made of the meeting and
the line of the request, so the same request heard again doesn't put it in twice. A stop ends the waiting.

**For the voice.** An answer goes out as `AnswerPiece`s while it's written, and then as a whole as `AnswerGiven`. Each
piece may be spoken at once. `StopSpeaking` means: be silent now. It's published as soon as somebody says so, before the
line has ended. The voice says `AgentChanged` with `speaking` while it speaks and `listening` when it's done.
Only in between can it be stopped, and the ten seconds for asking again start when it's done.
"""
