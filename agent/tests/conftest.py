"""No test sends sound to a paid service or writes into a team's sheet. Their tests have stand-ins on this machine."""

import pytest


@pytest.fixture(autouse=True)
def no_speech_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_HEARING_SERVICE", "off")


@pytest.fixture(autouse=True)
def no_sheet(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_SHEET_URL", "")
