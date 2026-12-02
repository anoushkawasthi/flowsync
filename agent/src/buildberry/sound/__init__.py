"""The meeting's sound: where it comes from, what time it is in it, and where it's kept.

- `source.py`: what a source of sound is, and `listen`, which takes a meeting's sound into the program
- `clock.py`: the meeting's time, counted from the sound itself
- `recording.py`: a source that plays a sound file as if it were a microphone
- `saver.py`: the saved sound, and cuts out of it
- `part.py`: plays the recording that a meeting is started with

**Every time in a meeting is a place in its sound.** 60,000 is where the sixtieth second of sound ends, however long it
took to arrive. The live text, the saved sound and `SoundReached` all use it, so a cut made from a line's `start` and
`end` has that line in it. A stretch that was lost keeps its place: it's a jump in the time, and silence in the saved
sound.
"""
