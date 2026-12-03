"""What `agent/settings/claude.toml` may say, and what a call costs by it."""

from datetime import date
from typing import Literal, Self

from pydantic import Field, model_validator

from ..settings import Settings

type Use = Literal["building", "live", "pull_requests"]
type Effort = Literal["low", "medium", "high", "xhigh", "max"]


class Tokens(Settings):
    """The tokens of one call, as Claude counted them. Thinking is part of `output`."""

    input: int = 0
    cache_write: int = 0
    cache_read: int = 0
    output: int = 0

    @property
    def prompt(self) -> int:
        return self.input + self.cache_write + self.cache_read


class Rates(Settings):
    """US dollars for a million tokens."""

    input: float = Field(gt=0)
    cache_write: float = Field(gt=0)
    cache_read: float = Field(gt=0)
    output: float = Field(gt=0)

    def cost(self, tokens: Tokens) -> float:
        return (
            tokens.input * self.input
            + tokens.cache_write * self.cache_write
            + tokens.cache_read * self.cache_read
            + tokens.output * self.output
        ) / 1_000_000


class LongRates(Rates):
    """What it costs when the prompt is longer than `over_tokens`."""

    over_tokens: int = Field(gt=0)


class Price(Rates):
    long: LongRates | None = None

    def cost(self, tokens: Tokens) -> float:
        if self.long is not None and tokens.prompt > self.long.over_tokens:
            return self.long.cost(tokens)
        return super().cost(tokens)


class Search(Settings):
    """What one search of the web costs on top of the tokens."""

    usd: float = Field(gt=0)
    most_tokens: int = Field(gt=0, description="More than what it finds adds to the prompt.")


class Prices(Settings):
    checked: date = Field(description="The day somebody last compared them with Anthropic's page.")
    search: Search
    models: dict[str, Price]


class Job(Settings):
    """One thing Claude does for the program, and how."""

    model: str
    effort: Effort
    thinking: bool = Field(
        default=True, description="Think before the reply. Only Haiku can do without, at most at the effort `high`."
    )
    most_tokens: int = Field(gt=0, description="Thinking and reply together. A reply that needs more is cut short.")
    seconds: float = Field(gt=0, description="How long one try may take. With tools, how long all of it may take.")
    searches: int = Field(default=0, ge=0, description="How often it may search the web for one reply.")
    rounds: int = Field(default=0, ge=0, description="How often it may ask for tools of ours before it has to reply.")
    keep_trace_text: bool = True


class ClaudeSettings(Settings):
    use: Use
    limit_building_usd: float = Field(ge=0)
    limit_live_usd: float = Field(ge=0)
    limit_pull_requests_usd: float = Field(ge=0)
    saving_model: str
    tries: int = Field(ge=1)
    offline: bool
    jobs: dict[str, Job]
    prices: Prices

    @model_validator(mode="after")
    def _every_model_has_a_price(self) -> Self:
        used = {self.saving_model, *(job.model for job in self.jobs.values())}
        if unknown := used - self.prices.models.keys():
            raise ValueError(f"there's no price for {', '.join(sorted(unknown))}")
        return self

    def limit_usd(self, use: Use) -> float:
        limits = {
            "building": self.limit_building_usd,
            "live": self.limit_live_usd,
            "pull_requests": self.limit_pull_requests_usd,
        }
        return limits[use]
