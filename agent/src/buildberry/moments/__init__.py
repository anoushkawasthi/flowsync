"""The moment a decision was made, to hear again, and the forgetting of everything else.

- `clips.py`: finds the moment in the talk, and cuts its clip out of the saved sound
- `forget.py`: deletes what's too old, and a meeting's voices when somebody asks
- `part.py`: cuts a clip for every new record, and looks for what's too old when the program starts and once a day

A clip is `clips/<clip>.wav` in the data folder, and a page plays it from `/api/clips/<clip>`. Its name comes from its
decision. The private half of the record has the name and where in the meeting the clip begins, or says why there's no
clip.
"""
