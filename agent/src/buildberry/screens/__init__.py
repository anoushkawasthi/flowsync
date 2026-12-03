"""Pictures of the screen that somebody shares in a Google Meet call, on the cards that came of what was said then.

- `pictures.py`: tells a real JPEG or WebP, and its size
- `keep.py`: keeps the last few minutes in memory, and saves the picture a new job, idea or decision needs
- `saved.py`: the saved pictures, and their deleting with a meeting's voices
- `part.py`: runs it during `buildberry start`
- `messages.py`: what `hub/routes/screens.py` hands this part

The add-on in the agent's browser takes the pictures, and `deploy/meet/room/hand.py` posts them to `/api/screens`.
A picture that no card needs is never saved, and memory is empty after each meeting.
"""
