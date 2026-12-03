"""The names people see. They're written down once, in `contracts/brand.json`.

Text for people takes them from here, so nothing else in the code spells them out.
"""

from functools import cache

from pydantic import BaseModel, ConfigDict

from .places import CONTRACTS


class Name(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str
    label: str | None
    """The plain words shown beside the name. The product itself has none."""


class Brand(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    product: Name
    agent: Name
    site: Name
    pr_check: Name
    extension: Name
    chrome_extension: Name


@cache
def brand() -> Brand:
    return Brand.model_validate_json((CONTRACTS / "brand.json").read_bytes())
