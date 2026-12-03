"""The agent's voice: it speaks the answers through the room's speaker, and stops when it's told to.

- `part.py`: the part that runs during `buildberry start`
- `speak.py`: takes each answer while it's being written, speaks it, and says how much of it was heard
- `sarvam.py`: the service that makes the sound
- `script.py`: how a text is spelled for the voice, which nobody sees
- `silence.py`: cuts off the silence around it
- `chimes.py`: the soft sounds when a conversation with it begins and when it's over
- `own.py`: takes the agent's own words out of what the microphone hears
- `timings.py`: how long people waited, which `buildberry timings` prints

`called` decides what's an answer and when to stop: this reads `AnswerPiece`, `AnswerGiven` and `StopSpeaking`, and
plays a chime for `ConversationBegan` and `ConversationOver`. Nothing is spoken before the answer. While it speaks it
says so with `AgentChanged`, and it sends each answer once more with what was really heard. The sound goes out through
the same `SoundLine` that the microphone comes in by, so it makes no difference where that is.

When it's muted, when nothing is there to play it, or when the service fails, an answer is only written.
"""
