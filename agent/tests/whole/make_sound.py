"""Make the sound of the meeting, with computer voices, as `buildberry make-dialogue` does.

    cd agent && uv run --with kokoro-onnx==0.6.1 python -m tests.whole.make_sound

It writes `meeting.ogg`, and when each line is said. How long people wait before a line is up to whoever plays it.
"""

import json

import numpy as np

from buildberry.commands.make_dialogue import FOLDER, RATE, SAMPLES_IN_MS, VOICES, _kokoro, _only_the_voice, _write

from .meeting import HERE, SOUND, TIMES, the_meeting

BETWEEN = 300
"""Milliseconds of silence between two lines in the file."""


def main() -> None:
    meeting = the_meeting()
    known, more = (json.loads((folder / "say.json").read_text(encoding="utf-8")) for folder in (FOLDER, HERE))
    VOICES.update(meeting.voices)
    speak = _kokoro({kind: known[kind] | more[kind] for kind in known})
    silence = np.zeros(BETWEEN * SAMPLES_IN_MS, np.float32)
    parts, times, at = [silence], {}, BETWEEN
    for line in meeting.lines:
        print(f"{line.who}: {line.text}", flush=True)
        said = _only_the_voice(speak(line.text, line.who))
        times[line.id] = (at, at + len(said) // SAMPLES_IN_MS)
        parts += [said, silence]
        at = times[line.id][1] + BETWEEN
    sound = np.concatenate(parts)
    _write(SOUND, sound)
    TIMES.write_text(json.dumps(times, indent=2) + "\n", encoding="utf-8")
    print(f"{len(meeting.lines)} lines, {len(sound) / RATE:.0f} s, {SOUND.stat().st_size // 1000} kB")


if __name__ == "__main__":
    main()
