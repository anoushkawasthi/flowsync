"""Prompts are files with a version: `agent/prompts/<name>/v<number>.md`. A version that was used is never changed."""

import hashlib
from dataclasses import dataclass

from .. import places


@dataclass(frozen=True)
class Prompt:
    name: str
    version: int
    text: str

    @property
    def label(self) -> str:
        return f"{self.name}/v{self.version}"

    @property
    def fingerprint(self) -> str:
        """Changes with the text, so a trace shows if a version was changed after all."""
        return hashlib.sha256(self.text.encode()).hexdigest()[:12]


def prompt(name: str, version: int) -> Prompt:
    path = places.PROMPTS / name / f"v{version}.md"
    return Prompt(name, version, path.read_text(encoding="utf-8").strip())
