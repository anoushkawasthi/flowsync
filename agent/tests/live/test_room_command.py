"""`buildberry room`, with a made-up Docker that writes down what it's asked."""

from pathlib import Path

import pytest
from fastapi import FastAPI
from starlette.testclient import TestClient

from buildberry.commands.room import Do, run
from buildberry.hub.routes.room import router


@pytest.fixture
def docker(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """The file with what Docker was asked, and the values it got."""
    asked, command = tmp_path / "asked", tmp_path / "bin" / "docker"
    command.parent.mkdir()
    command.write_text(f'#!/bin/sh\n{{ echo "asked: $*"; env; }} > {asked}\n')
    command.chmod(0o755)
    monkeypatch.setenv("PATH", f"{command.parent}:/usr/bin:/bin")
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    monkeypatch.setenv("BUILDBERRY_SOUND_ROOM_PORT", "20558")
    monkeypatch.delenv("COMPOSE_PROJECT_NAME", raising=False)
    return asked


def test_the_password_is_made_once_and_docker_never_gets_it(docker: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run(Do.start)
    started = capsys.readouterr().out
    file = docker.parent / "data" / "room" / "password"
    password = file.read_text()
    assert len(password) >= 20
    assert file.stat().st_mode & 0o777 == 0o600
    assert password not in started + docker.read_text()
    run(Do.restart)
    run(Do.link)
    assert capsys.readouterr().out.strip() == f"http://localhost:20558/#{password}"


@pytest.mark.parametrize("do", [Do.start, Do.stop, Do.restart])
def test_it_only_touches_the_room(do: Do, docker: Path) -> None:
    run(do)
    asked, *values = docker.read_text().splitlines()
    assert asked.startswith("asked: compose ")
    assert asked.endswith(" room")
    assert "COMPOSE_PROJECT_NAME=buildberry" in values
    assert "ROOM_PORT=20558" in values


def test_a_page_finds_the_private_view(docker: Path) -> None:
    app = FastAPI()
    app.include_router(router)
    answer = TestClient(app).get("/api/room", follow_redirects=False)
    assert answer.status_code == 307
    assert answer.headers["location"] == "http://localhost:20558"
