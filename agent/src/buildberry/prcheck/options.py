"""What `agent/settings/prcheck.toml` may say."""

from pydantic import Field

from ..settings import Settings, load


class PrCheckSettings(Settings):
    site_address: str
    github_api: str
    github_web: str
    seconds: float = Field(gt=0)
    most_lines_per_file: int = Field(gt=0)
    most_lines: int = Field(gt=0)
    most_decisions: int = Field(gt=0)


def settings() -> PrCheckSettings:
    return load("prcheck", PrCheckSettings)
