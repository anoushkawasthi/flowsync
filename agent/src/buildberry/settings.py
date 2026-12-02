"""Settings and keys.

**Settings** are for what a person may want to change without touching code. Each feature has one file,
`agent/settings/<feature>.toml`, and one model that says what may be in it:

    class HubSettings(Settings):
        port: int

    settings = load("hub", HubSettings)

An environment variable wins over the file, so two copies of the program can run on one server:
`BUILDBERRY_HUB_PORT=9000` sets `port` in `hub.toml`. This works for single values, and not for lists or tables.

**Keys** are secret, so they're never in a settings file. They come from the environment or from `agent/.env`.
"""

import os
import tomllib
from typing import Literal

from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

from .places import AGENT, SETTINGS

type Service = Literal["claude", "sarvam", "soniox"]


class Settings(BaseModel):
    """The base of every feature's settings. A name that isn't in the model is refused."""

    model_config = ConfigDict(extra="forbid", frozen=True)


class SettingsError(Exception):
    """A settings file that's missing or wrong, or a missing key. The message says what to do."""


def load[S: Settings](feature: str, kind: type[S]) -> S:
    """Read one feature's settings."""
    path = SETTINGS / f"{feature}.toml"
    try:
        values = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise SettingsError(f"There's no settings file {path}.") from None
    except tomllib.TOMLDecodeError as error:
        raise SettingsError(f"{path} can't be read: {error}.") from None
    for name in kind.model_fields:
        variable = f"BUILDBERRY_{feature}_{name}".upper()
        if variable in os.environ:
            values[name] = os.environ[variable]
    try:
        return kind.model_validate(values)
    except ValidationError as error:
        problems = "; ".join(f"{'.'.join(map(str, problem['loc']))}: {problem['msg']}" for problem in error.errors())
        raise SettingsError(f"{path} has a problem. {problems}.") from None


def key(service: Service) -> SecretStr:
    """The key for a paid service. It's never put into the environment, so no other program gets it."""
    name = f"BUILDBERRY_{service.upper()}_KEY"
    value = os.environ.get(name) or dotenv_values(AGENT / ".env").get(name)
    if not value:
        raise SettingsError(f"There's no key for {service}. Put {name}=... in {AGENT / '.env'}.")
    return SecretStr(value)
