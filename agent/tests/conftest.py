"""No test sends sound to a paid service. Those of the services have stand-ins on this machine."""

import pytest


@pytest.fixture(autouse=True)
def no_speech_service(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("BUILDBERRY_HEARING_SERVICE", "off")
