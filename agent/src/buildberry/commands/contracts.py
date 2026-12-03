"""Write the JSON and TypeScript files of the shared patterns."""

import json
import subprocess
from importlib import import_module
from pathlib import Path
from typing import Annotated, Any, TypeAliasType

import typer
from pydantic import TypeAdapter
from pydantic.json_schema import GenerateJsonSchema

from buildberry.contracts import sound
from buildberry.contracts.base import Pattern
from buildberry.places import CONTRACTS

FILES = ("decision", "steps", "events", "call", "sound", "pr_check")
"""The files in `buildberry/contracts` that other languages need. Each becomes `<name>.schema.json`."""

TS_TOP = """\
// Made from the Python models by `uv run buildberry contracts`. Don't edit it by hand.
//
// What each message is for, and how they work together, is at the top of the file it comes from in
// `agent/src/buildberry/contracts/`.

/** The names people see. Text for people takes them from here. */
export { default as brand } from "../brand.json" with { type: "json" };
"""


class _Schema(GenerateJsonSchema):
    def field_title_should_be_set(self, schema: Any) -> bool:
        return False

    def ser_schema(self, schema: Any) -> None:
        """Describe a pattern by its fields, even if it has its own way of writing them, as CardChanges has."""


def _patterns(file: str) -> dict[str, Any]:
    """Every pattern that this file defines, by name. Bases that only others build on are left out."""
    module = import_module(f"buildberry.contracts.{file}")
    return {
        name: thing
        for name, thing in vars(module).items()
        if getattr(thing, "__module__", None) == module.__name__
        and (
            isinstance(thing, TypeAliasType)
            or (isinstance(thing, type) and issubclass(thing, Pattern) and not thing.__subclasses__())
        )
    }


def _schema(patterns: dict[str, Any]) -> dict[str, Any]:
    _, schema = TypeAdapter.json_schemas(
        [(name, "serialization", TypeAdapter(pattern)) for name, pattern in patterns.items()],
        schema_generator=_Schema,
    )
    return schema


def _typescript(patterns: dict[str, Any]) -> str:
    made = subprocess.run(
        ["node", "write-ts.mjs"],
        cwd=CONTRACTS,
        input=json.dumps(_schema(patterns)),
        text=True,
        capture_output=True,
    )
    if made.returncode:
        raise SystemExit(f"{made.stderr}\nCould not write the TypeScript file. Is `npm ci` done in contracts/?")
    numbers = {
        name: getattr(sound, name)
        for name in (
            "PIECE_MS",
            "MICROPHONE_RATE",
            "VOICE_RATE",
            "MICROPHONE_BYTES",
            "VOICE_BYTES",
            "KEEP_MS",
        )
    }
    constants = (
        "/** The numbers of the sound format. The bytes are those of one piece's samples. */\n"
        f"export const SOUND = {json.dumps(numbers, indent=2)} as const;\n"
    )
    return "\n".join((TS_TOP, constants, made.stdout))


def written() -> dict[Path, str]:
    """Every file this command writes, and what belongs in it."""
    files: dict[Path, str] = {}
    everything: dict[str, Any] = {}
    for file in FILES:
        patterns = _patterns(file)
        everything |= patterns
        schema = {
            "$schema": "https://json-schema.org/draft/2020-12/schema",
            "$comment": f"Made from agent/src/buildberry/contracts/{file}.py by `uv run buildberry contracts`.",
            **_schema(patterns),
        }
        files[CONTRACTS / f"{file}.schema.json"] = json.dumps(schema, indent=2, ensure_ascii=False) + "\n"
    files[CONTRACTS / "ts" / "index.ts"] = _typescript(everything)
    return files


def run(
    check: Annotated[bool, typer.Option("--check", help="Change nothing, and fail if a file is out of date.")] = False,
) -> None:
    old = []
    for path, content in written().items():
        if path.exists() and path.read_text(encoding="utf-8") == content:
            continue
        old.append(path.relative_to(CONTRACTS.parent).as_posix())
        if not check:
            path.parent.mkdir(exist_ok=True)
            path.write_text(content, encoding="utf-8")
    if check and old:
        raise SystemExit(f"Out of date: {', '.join(old)}. Run `uv run buildberry contracts` in agent/.")
    print(f"Wrote {', '.join(old)}." if old else "The JSON and TypeScript files are up to date.")
