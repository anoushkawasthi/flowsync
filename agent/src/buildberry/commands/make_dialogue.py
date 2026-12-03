"""Make the test dialogue's sound, with two computer voices.

It writes the sound of both versions, and when each line is said, into `contracts/samples/dialogue/`. Run it again after
changing the dialogue or the agent's name:

    uv run --with kokoro-onnx==0.6.1 buildberry make-dialogue

The voices are Kokoro-82M, which runs on an ordinary processor. Its model is under the Apache 2.0 licence. The library
that runs it is under the MIT licence, and uses espeak-ng (GPL 3) to find out how words sound. None of them is part of
the program: `--with` installs them for this command alone. The model is downloaded once, about 120 MB.
"""

import hashlib
import os
import re
import urllib.request
from collections.abc import Callable
from importlib import import_module
from pathlib import Path
from typing import Any

import av
import numpy as np
from indic_transliteration import sanscript
from numpy.typing import NDArray
from pydantic import TypeAdapter

from buildberry.brand import brand
from buildberry.hearing.dialogue import FOLDER, VERSIONS, Dialogue, Spoken, dialogue, sound_of

type Samples = NDArray[np.float32]
type Speak = Callable[[str, str], Samples]
"""Says a text in the voice of a speaker."""

RATE = 24_000
SAMPLES_IN_MS = RATE // 1000

BEFORE = 1000
"""Milliseconds of silence before the first line, and after the last."""
BETWEEN = (450, 850)
"""The shortest and longest silence between two lines."""
FOR_AN_ANSWER = 6000
"""The silence after a line that calls the agent, so there's time for its answer."""
FOR_THE_HAND = 30_000
"""More silence at the end when the agent's hand should go up, so there's time for it and for calling on it."""

VOICES = {"speaker-1": "hf_alpha", "speaker-2": "hm_omega"}
SAY_IT_BY = "Kokoro-82M"
MODEL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
MODEL_FILES = {
    "kokoro-v1.0.int8.onnx": "6e742170d309016e5891a994e1ce1559c702a2ccd0075e67ef7157974f6406cb",
    "voices-v1.0.bin": "bca610b8308e8d99f32e6fe4197e7ec01679264efed0cac9140fe9c29f1fbf7d",
}


def run() -> None:
    speak = _remembering(_kokoro())
    for version in VERSIONS:
        script = dialogue(version)
        sound, times = _put_together(script, speak)
        path = sound_of(version)
        _write(path, sound)
        spoken = Spoken(agent=brand().agent.name, voices=SAY_IT_BY, times=times)
        path.with_suffix(".times.json").write_text(spoken.model_dump_json(indent=2) + "\n", encoding="utf-8")
        print(f"{path.name}: {len(script.lines)} lines, {len(sound) / RATE:.0f} s, {path.stat().st_size // 1000} kB")


def _put_together(script: Dialogue, speak: Speak) -> tuple[Samples, dict[str, tuple[int, int]]]:
    """The lines one after another, and where each one starts and ends in milliseconds."""
    calls = {call.line for call in script.answers.calls}
    parts: list[Samples] = [np.zeros(BEFORE * SAMPLES_IN_MS, np.float32)]
    times = {}
    at = BEFORE
    for number, line in enumerate(script.lines):
        said = _only_the_voice(speak(line.text, line.speaker))
        shortest, longest = BETWEEN
        pause = FOR_AN_ANSWER if line.id in calls else shortest + number * 170 % (longest - shortest)
        times[line.id] = (at, at + len(said) // SAMPLES_IN_MS)
        parts += [said, np.zeros(pause * SAMPLES_IN_MS, np.float32)]
        at = times[line.id][1] + pause
    goes_up = any(against.hand == "up" for against in script.answers.against_a_decision)
    after = BEFORE + (FOR_THE_HAND if goes_up else 0)
    return np.concatenate([*parts, np.zeros(after * SAMPLES_IN_MS, np.float32)]), times


def _only_the_voice(said: Samples) -> Samples:
    """Without the silence around it, in whole milliseconds, and as loud as every other line."""
    loud = np.flatnonzero(np.abs(said) > 0.02 * np.abs(said).max())
    first = loud[0] // SAMPLES_IN_MS * SAMPLES_IN_MS
    said = said[first : loud[-1] + 1]
    said = np.pad(said, (0, -len(said) % SAMPLES_IN_MS))
    return said * np.float32(0.1 / np.sqrt(np.mean(said**2)))


def _write(path: Path, sound: Samples) -> None:
    samples = (np.clip(sound, -1, 1) * 32767).astype(np.int16)
    with av.open(str(path), "w", format="ogg") as file:
        stream = file.add_stream("libopus", rate=RATE, layout="mono", bit_rate=24_000)
        frame = av.AudioFrame.from_ndarray(samples[np.newaxis], format="s16", layout="mono")
        frame.rate = RATE
        file.mux([*stream.encode(frame), *stream.encode(None)])


def _remembering(speak: Speak) -> Speak:
    """Most lines are in both versions, and speaking takes longer than anything else."""
    said: dict[tuple[str, str], Samples] = {}

    def remembering(text: str, speaker: str) -> Samples:
        if (text, speaker) not in said:
            print(f"{speaker}: {text}", flush=True)
            said[text, speaker] = speak(text, speaker)
        return said[text, speaker]

    return remembering


def _kokoro(say: dict[str, dict[str, str]] | None = None) -> Speak:
    try:
        kokoro_onnx: Any = import_module("kokoro_onnx")
    except ModuleNotFoundError:
        raise SystemExit(
            "The voices aren't installed. Run `uv run --with kokoro-onnx==0.6.1 buildberry make-dialogue`."
        ) from None
    model, voices = (_downloaded(name, checksum) for name, checksum in MODEL_FILES.items())
    kokoro = kokoro_onnx.Kokoro(str(model), str(voices))
    to_say = _Pronunciation(say)

    def speak(text: str, speaker: str) -> Samples:
        sounds = kokoro.tokenizer.phonemize(to_say(text), "hi")
        sounds = re.sub(r"\([a-z-]+\)", "", sounds)  # marks where the language changes, and it would be read aloud
        said, _ = kokoro.create(sounds, voice=VOICES[speaker], lang="hi", is_phonemes=True)
        return np.asarray(said, np.float32)

    return speak


class _Pronunciation:
    """Writes Hindi words in Hindi letters, for a voice that would read them as English otherwise."""

    def __init__(self, say: dict[str, dict[str, str]] | None = None) -> None:
        say = say or TypeAdapter(dict[str, dict[str, str]]).validate_json((FOLDER / "say.json").read_bytes())
        self._english = say["english"]
        self._hindi = {
            word: sanscript.transliterate(sounds, sanscript.ITRANS, sanscript.DEVANAGARI)
            for word, sounds in say["hindi"].items()
        }

    def __call__(self, text: str) -> str:
        return re.sub(r"\w+(?:\.\w+)?", lambda word: self._one(word[0]), text)

    def _one(self, word: str) -> str:
        return self._english.get(word) or self._hindi.get(word.lower(), word)


def _downloaded(name: str, checksum: str) -> Path:
    cache = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "buildberry" / "kokoro"
    path = cache / name
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        print(f"Downloading {name}", flush=True)
        partly = path.with_suffix(".part")
        urllib.request.urlretrieve(MODEL + name, partly)
        partly.rename(path)
    with path.open("rb") as file:
        if hashlib.file_digest(file, "sha256").hexdigest() != checksum:
            raise SystemExit(f"{path} isn't the file it should be. Delete it and run this again.")
    return path
