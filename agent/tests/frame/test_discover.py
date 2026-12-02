"""A file that's dropped in is picked up, and no list is edited."""

import importlib
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

import buildberry
from buildberry import cli, commands, discover
from buildberry.bus import Bus
from buildberry.hub import routes


@pytest.fixture
def new_files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[Path]:
    """A folder that counts as part of the program, so a test adds a file to it as a feature would."""
    for package, folder in ((buildberry, "."), (commands, "commands"), (routes, "routes")):
        (tmp_path / folder).mkdir(exist_ok=True)
        monkeypatch.setattr(package, "__path__", [*package.__path__, str(tmp_path / folder)])
    before = set(sys.modules)
    importlib.invalidate_caches()
    yield tmp_path
    for name in set(sys.modules) - before:
        if name.startswith("buildberry."):
            del sys.modules[name]


def run(monkeypatch: pytest.MonkeyPatch, *arguments: str) -> int | str | None:
    monkeypatch.setattr(sys, "argv", ["buildberry", *arguments])
    try:
        cli.main()
    except SystemExit as stopped:
        return stopped.code
    return 0


def test_a_new_command(new_files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]) -> None:
    (new_files / "commands" / "say_hello.py").write_text(
        '"""Say hello to somebody."""\n\ndef run(name: str, loud: bool = False) -> None:\n'
        '    print(f"HELLO {name}" if loud else f"hello {name}")\n'
    )
    (new_files / "commands" / "_helper.py").write_text("")

    assert run(monkeypatch) == 0
    shown = capsys.readouterr().out
    assert "say-hello" in shown and "Say hello to somebody." in shown and "helper" not in shown

    assert run(monkeypatch, "say-hello", "Asha", "--loud") == 0
    assert capsys.readouterr().out == "HELLO Asha\n"
    assert run(monkeypatch, "say-hello") == 2
    assert "say-hello" in str(run(monkeypatch, "say-helo"))


def test_one_broken_command_does_not_break_the_others(
    new_files: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    (new_files / "commands" / "broken.py").write_text('"""Needs something."""\nimport not_installed\n')
    (new_files / "commands" / "fine.py").write_text('"""Works."""\ndef run() -> None: print("fine")\n')
    assert run(monkeypatch, "fine") == 0
    assert run(monkeypatch, "--help") == 0
    assert "Needs something." in capsys.readouterr().out


def test_a_new_web_address(new_files: Path) -> None:
    (new_files / "routes" / "clips.py").write_text(
        "from fastapi import APIRouter\n\nrouter = APIRouter()\n\n"
        '@router.get("/clips/{clip}")\ndef clip(clip: str) -> str:\n    return clip\n'
    )
    app = FastAPI()
    for router in discover.routers():
        app.include_router(router)
    assert TestClient(app).get("/clips/clip-1").json() == "clip-1"


async def test_a_new_part(new_files: Path) -> None:
    (new_files / "echo").mkdir()
    (new_files / "echo" / "__init__.py").write_text("")
    (new_files / "echo" / "part.py").write_text('FEATURES = ("ask",)\n\nasync def run(bus):\n    bus.close()\n')
    (new_files / "no_part").mkdir()
    (new_files / "no_part" / "__init__.py").write_text("")

    part = next(part for part in discover.parts() if part.name == "echo")
    assert part.features == ("ask",)
    await part.run(bus := Bus())
    with pytest.raises(RuntimeError):
        bus.publish(None)  # type: ignore[arg-type]
    assert "no_part" not in [part.name for part in discover.parts()]
