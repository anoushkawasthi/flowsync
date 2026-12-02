"""What gets installed: no PyTorch at all, and no sound libraries for the pull request check."""

import os
import re
import subprocess
from pathlib import Path

from buildberry.places import AGENT, REPO

PYTORCH = {"torch", "torchaudio", "torchvision", "transformers"}
FOR_MEETINGS = {"av", "fastapi", "numpy", "onnxruntime", "pipecat-ai", "soundfile", "soxr", "uvicorn"}


def in_the_lock() -> set[str]:
    return set(re.findall(r'^name = "([^"]+)"', (AGENT / "uv.lock").read_text(), re.MULTILINE))


def test_there_is_no_pytorch() -> None:
    assert in_the_lock() >= FOR_MEETINGS
    assert not PYTORCH & in_the_lock()


def test_the_small_set_installs_and_runs_without_sound_libraries(tmp_path: Path) -> None:
    environment = {**os.environ, "UV_PROJECT_ENVIRONMENT": str(tmp_path / "venv")}
    environment.pop("VIRTUAL_ENV", None)

    def run(*command: str) -> str:
        done = subprocess.run(command, cwd=AGENT, env=environment, capture_output=True, text=True)
        assert done.returncode == 0, done.stderr
        return done.stdout

    run("uv", "sync", "--frozen", "--no-default-groups")
    installed = {line.partition("==")[0] for line in run("uv", "pip", "freeze", "-p", str(tmp_path / "venv")).split()}
    assert {"anthropic", "pydantic"} <= installed
    assert not FOR_MEETINGS & installed

    python = str(tmp_path / "venv" / "bin" / "python")
    run(python, "-m", "buildberry.cli", "--help")
    run(python, "-c", "import buildberry.contracts.pr_check, buildberry.contracts.replay, buildberry.settings")


def test_git_ignores_the_keys() -> None:
    asked = subprocess.run(
        ["git", "check-ignore", "-v", "agent/.env"],
        cwd=REPO,
        capture_output=True,
        text=True,
    )
    assert asked.stdout.startswith(".gitignore:")
