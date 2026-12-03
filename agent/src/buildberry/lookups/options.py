from pydantic import Field

from ..settings import Settings, load


class LookupsSettings(Settings):
    keep_seconds: float = Field(ge=0)
    seconds: float = Field(gt=0)


def settings() -> LookupsSettings:
    return load("lookups", LookupsSettings)
