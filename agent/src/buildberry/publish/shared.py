"""From a decision record to its file in the project's repo.

Only the shared half goes into the file, and each of its texts is gone through once more on the way. What's taken out:

- the names that people gave in the team's meetings, and email addresses, as `notes/names.py` says
- the words the decision was made with, wherever they're a whole phrase. Only the title may say the same as they do,
  because without it there'd be no decision to save

Other people's names can't be known here. Whoever writes the record is told to leave them out.
"""

import json
from typing import Any

from ..claude import find_quote
from ..contracts.decision import DecisionRecord, SharedDecision
from ..notes.names import People, tidy

QUOTE_WORDS = 5
"""Fewer words than this can be in a sentence by chance, such as "a hundred requests per minute"."""

_NO_TEXT = {"id", "status", "kind", "comparison", "decided_at", "meeting_id"}
_IDS = {"replaces", "replaced_by", "depends_on", "conflicts_with"}


def people_named(record: DecisionRecord) -> set[str]:
    """The names in the private half."""
    private = record.private
    names = {private.owner, private.confirmed_by, private.moment and private.moment.speaker}
    return {name for name in names if name}


def for_the_repo(record: DecisionRecord, people: People) -> SharedDecision:
    """The shared half with nothing private left in it. Its ID and the ones it links to stay as they are."""
    said = tidy(record.private.moment.words) if record.private.moment else ""
    if len(said.split()) < QUOTE_WORDS:
        said = ""

    def clean(text: str) -> str:
        text = tidy(text)
        return "" if said and find_quote(said, text) else people.out_of(text)

    def clean_all(value: Any, name: str = "") -> Any:
        if name in _NO_TEXT | _IDS or not isinstance(value, dict | list | str):
            return value
        if isinstance(value, dict):
            return {key: clean_all(one, key) for key, one in value.items()}
        if isinstance(value, list):
            return [one for one in (clean_all(one, name) for one in value) if one]
        return clean(value)

    values = record.shared.model_dump(mode="json")
    title = people.out_of(tidy(values["title"]), in_doubt=True) or "Untitled"
    cleaned = clean_all(values)
    cleaned |= {"title": title, "choice": cleaned["choice"] or title}
    cleaned["rejected"] = [one for one in cleaned["rejected"] if one["option"]]
    cleaned["conditions"] = [_still_checked(one) for one in cleaned["conditions"] if one["text"]]
    cleaned["covers"]["files"] = [path for path in values["covers"]["files"] if not people.are_in(path, in_doubt=True)]
    if values["meeting_id"] and people.are_in_id(values["meeting_id"]):
        cleaned["meeting_id"] = None
    return SharedDecision.model_validate_json(json.dumps(cleaned))


def _still_checked(condition: dict[str, Any]) -> dict[str, Any]:
    """The condition, for a person only if what a computer would look at is gone."""
    check = condition["check"]
    return condition | {"check": check if check and all(one != "" for one in check.values()) else None}


def ids_in(shared: SharedDecision) -> set[str]:
    """The decision's own ID and those it links to."""
    linked = {*shared.replaces, *shared.depends_on, *shared.conflicts_with}
    return {shared.id, *linked, *([shared.replaced_by] if shared.replaced_by else [])}
