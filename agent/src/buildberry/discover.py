"""Finds commands, web addresses and parts by the files that are there, so nobody edits a shared list.

| To add | Make the file | With |
|---|---|---|
| a command | `commands/<name>.py` | `run`, a function that Typer can read |
| web addresses | `hub/routes/<name>.py` | `router`, a FastAPI router |
| a part that runs during `buildberry start` | `<part>/part.py` | `run(bus)`, and `FEATURES` if it adds any |
| settings | `agent/settings/<name>.toml` | see `settings.py` |

A file whose name starts with `_` is never picked up.
"""

import ast
import pkgutil
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path
from types import ModuleType
from typing import TYPE_CHECKING

import buildberry
from buildberry import commands as command_files

from .bus import Bus
from .contracts.events import Feature

if TYPE_CHECKING:
    from fastapi import APIRouter


@dataclass(frozen=True)
class Command:
    """One command, known by its file alone. The file hasn't been run."""

    name: str
    module: str
    summary: str


@dataclass(frozen=True)
class Part:
    """One part of the running program. It gets the bus, and runs until it's cancelled."""

    name: str
    run: Callable[[Bus], Awaitable[None]]
    features: tuple[Feature, ...]
    """What it switches on. The hub puts these in `hello`."""


def _modules(package: ModuleType) -> Iterator[str]:
    for found in sorted(pkgutil.iter_modules(package.__path__), key=lambda found: found.name):
        if not found.name.startswith("_"):
            yield found.name


def commands() -> dict[str, Command]:
    """Every command, by the name people type."""
    found = {}
    for module in _modules(command_files):
        full = f"{command_files.__name__}.{module}"
        spec = find_spec(full)
        assert spec is not None and spec.origin is not None
        documentation = ast.get_docstring(ast.parse(Path(spec.origin).read_text(encoding="utf-8"))) or ""
        name = module.replace("_", "-")
        found[name] = Command(name, full, documentation.partition("\n")[0])
    return found


def routers() -> "list[APIRouter]":
    """Every router in `hub/routes`, for the hub to serve."""
    routes = import_module("buildberry.hub.routes")
    return [import_module(f"{routes.__name__}.{module}").router for module in _modules(routes)]


def parts() -> list[Part]:
    """Every part that has a `part.py`."""
    found = []
    for package in _modules(buildberry):
        full = f"{buildberry.__name__}.{package}"
        spec = find_spec(full)
        if spec is None or spec.submodule_search_locations is None or find_spec(f"{full}.part") is None:
            continue
        module = import_module(f"{full}.part")
        found.append(Part(package, module.run, tuple(getattr(module, "FEATURES", ()))))
    return found
