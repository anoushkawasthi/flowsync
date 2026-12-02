import os
from pathlib import Path

import pytest

from buildberry import places, settings
from buildberry.settings import Settings, SettingsError, key, load


class EchoSettings(Settings):
    port: int
    names: tuple[str, ...] = ()


@pytest.fixture
def folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(settings, "SETTINGS", tmp_path)
    monkeypatch.setattr(settings, "AGENT", tmp_path)
    for name in os.environ:
        if name.startswith("BUILDBERRY_"):
            monkeypatch.delenv(name)
    return tmp_path


def test_a_new_settings_file(folder: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (folder / "echo.toml").write_text('port = 8000\nnames = ["Asha"]\n')
    assert load("echo", EchoSettings) == EchoSettings(port=8000, names=("Asha",))
    monkeypatch.setenv("BUILDBERRY_ECHO_PORT", "9000")
    assert load("echo", EchoSettings).port == 9000


@pytest.mark.parametrize("content", [None, "port = ", "port = 'x'", "names = []", "port = 1\nprot = 2"])
def test_what_is_wrong_is_said(folder: Path, content: str | None) -> None:
    if content is not None:
        (folder / "echo.toml").write_text(content)
    with pytest.raises(SettingsError, match=r"echo\.toml"):
        load("echo", EchoSettings)


def test_a_key_comes_from_the_file_and_never_gets_into_the_environment(
    folder: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(SettingsError, match="BUILDBERRY_CLAUDE_KEY"):
        key("claude")
    (folder / ".env").write_text("BUILDBERRY_CLAUDE_KEY=made-up\nBUILDBERRY_SONIOX_KEY=\n")
    assert key("claude").get_secret_value() == "made-up"
    assert "made-up" not in repr(key("claude"))
    assert "BUILDBERRY_CLAUDE_KEY" not in os.environ
    with pytest.raises(SettingsError, match="soniox"):
        key("soniox")
    monkeypatch.setenv("BUILDBERRY_CLAUDE_KEY", "from-outside")
    assert key("claude").get_secret_value() == "from-outside"


def test_private_files_have_their_own_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_DATA", str(tmp_path / "data"))
    made = places.data_folder("meetings", "meeting-1")
    assert made == tmp_path / "data" / "meetings" / "meeting-1"
    assert made.is_dir()
    assert (tmp_path / "data").stat().st_mode & 0o077 == 0
    monkeypatch.delenv("BUILDBERRY_DATA")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert places.data_folder() == tmp_path / "buildberry-data"
    assert not places.data_folder().is_relative_to(places.REPO)
