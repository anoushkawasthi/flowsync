"""Talks to the script in the team's Google Sheet.

The script is `sheet.gs`, deployed by a person as a web app. It answers a POST with a redirect to a page that holds the
answer once. Whoever knows its address and the secret can write into the sheet, so neither is ever logged or shown in
an error.
"""

import asyncio
import json
import logging
import os
import re
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import quote

import httpx2
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, SecretStr, ValidationError

from .. import places
from ..brand import brand

log = logging.getLogger(__name__)

ADDRESS, SECRET = "BUILDBERRY_SHEET_URL", "BUILDBERRY_SHEET_SECRET"
VERSION = 3

SECONDS = 20.0
"""How long one request may take. Google mostly answers within a few seconds, also when it has to wake the script up."""

TRIES = 3
"""Now and then Google never answers a request, and answers the same one at once when it comes again."""

_SCRIPT = Path(__file__).with_name("sheet.gs")
_AT_GOOGLE = re.compile(r"https://script\.google\.com/(?:a/[^/]+/)?macros/s/[\w-]+/exec")
_ON_THIS_MACHINE = re.compile(r"http://127\.0\.0\.1:\d+/macros/s/[\w-]+/exec")
_DOC_ADDRESS = re.compile(r"https://docs\.google\.com/document/d/[\w-]+/edit", re.ASCII)

type Problem = Literal["address", "private", "secret", "script", "setup", "busy", "network", "old_script"]


class SheetProblem(Exception):
    """The sheet can't be reached or used. The message says what to do."""

    def __init__(self, kind: Problem, message: str) -> None:
        super().__init__(message)
        self.kind: Problem = kind


class Place(BaseModel):
    """Where the sheet is, and what opens it."""

    model_config = ConfigDict(frozen=True)

    address: SecretStr
    secret: SecretStr


def env_file() -> Path:
    return places.AGENT / ".env"


def from_env(name: str) -> str:
    """From the environment, where an empty value switches it off, or from `agent/.env`."""
    if name in os.environ:
        return os.environ[name].strip()
    return (dotenv_values(env_file()).get(name) or "").strip()


def find_place() -> Place | None:
    """None if no sheet has been set up."""
    address, secret = from_env(ADDRESS), from_env(SECRET)
    if not address or not secret:
        return None
    return Place(address=SecretStr(address), secret=SecretStr(secret))


def is_address(text: str) -> bool:
    """Whether it looks like what Google gives a script that's deployed as a web app."""
    return bool(_AT_GOOGLE.fullmatch(text) or _ON_THIS_MACHINE.fullmatch(text))


def script(secret: str) -> str:
    """What a person pastes into the sheet."""
    text = _SCRIPT.read_text(encoding="utf-8")
    return text.replace("{product}", brand().product.name).replace("{secret}", secret)


def manifest() -> str:
    return _SCRIPT.with_name("appsscript.json").read_text(encoding="utf-8")


# What's sent and what comes back


class _Message(BaseModel):
    model_config = ConfigDict(frozen=True)


class Link(_Message):
    text: str
    url: str


class Row(_Message):
    """What a job's or a decision's row should say. Cells by the head of their column, days as 2026-12-31."""

    id: str
    cells: dict[str, str | Link]
    done: bool | None = None
    """Null for a decision."""
    heard: bool | None = None
    """What the program has read in the checkbox and dealt with."""
    withdrawn: bool = False


class Lists(_Message):
    """What the dropdowns have."""

    product: tuple[str, ...] = ()
    team: tuple[str, ...] = ()
    assigned_to: tuple[str, ...] = ()
    priority: tuple[str, ...] = ()


class Tick(_Message):
    id: str
    done: bool


class ReadRow(_Message):
    cells: dict[str, str]
    done: bool | str


class TypedRow(_Message):
    """A decision that somebody typed and made final. Its row has no ID yet."""

    decision: str
    why: str
    who: str
    when: str
    """A day as 2026-12-31, or whatever else is in the cell."""


class Claim(_Message):
    """The ID for a row that says this."""

    id: str
    row: TypedRow


class SheetAnswer(_Message):
    version: int
    sheet: str
    """Google's ID for the spreadsheet."""
    decisions: int | None = None
    """Google's number for its tab with the decisions. Scripts before version 3 don't say."""
    typed: tuple[TypedRow, ...] = ()
    claimed: tuple[str, ...] = ()
    """The IDs that have their row."""
    ticks: tuple[Tick, ...]
    """Where a checkbox is different from what the program last heard or wrote."""
    lists: Lists
    row: ReadRow | None = None

    @property
    def url(self) -> str:
        """The spreadsheet's own address, for people."""
        tab = "" if self.decisions is None else f"#gid={self.decisions}"
        return f"https://docs.google.com/spreadsheets/d/{quote(self.sheet, safe='')}/edit{tab}"


class _Answer(_Message):
    version: int
    problem: str | None = None
    note: str = ""


class _HidesAddresses(logging.Filter):
    """Keeps the sheet's address, and the one-time address of each answer, out of the HTTP library's log."""

    def filter(self, record: logging.LogRecord) -> bool:
        return "/macros/" not in record.getMessage()


_hides_addresses = _HidesAddresses()


class Sheet:
    def __init__(self, place: Place) -> None:
        for name in ("httpx2", "httpcore2.http11", "httpcore2.http2"):
            logging.getLogger(name).addFilter(_hides_addresses)
        self._place = place
        self._http = httpx2.AsyncClient(timeout=SECONDS, follow_redirects=True)

    async def __aenter__(self) -> Self:
        return self

    async def __aexit__(self, *_: object) -> None:
        await self._http.aclose()

    async def send(
        self,
        at: int,
        jobs: tuple[Row, ...] = (),
        decisions: tuple[Row, ...] = (),
        people: tuple[str, ...] = (),
        claims: tuple[Claim, ...] = (),
        *,
        read: str | None = None,
        forget_tests: bool = False,
    ) -> SheetAnswer:
        """Bring these rows up to date, and read the ticks and the dropdowns. Sending the same twice changes nothing.

        `at` grows with each request. What comes after something newer is left out.
        """
        body = {
            "at": at,
            "jobs": [row.model_dump() for row in jobs],
            "decisions": [row.model_dump() for row in decisions],
            "people": people,
            "claims": [claim.model_dump() for claim in claims],
            "read": read,
            "forget_tests": forget_tests,
        }
        return _read(await self._post(body))

    async def add_idea(self, idea: dict[str, str | None]) -> str:
        content = await self._plan(idea)
        url = content.get("doc")
        if isinstance(url, str) and _DOC_ADDRESS.fullmatch(url):
            return url
        raise _network("No save confirmation from Google Docs")

    async def remove_test_idea(self, idea: dict[str, str | None]) -> bool:
        content = await self._plan(idea, remove=True)
        removed = content.get("removed")
        if isinstance(removed, bool):
            return removed
        raise _network("No removal confirmation from Google Docs")

    async def _plan(self, idea: dict[str, str | None], *, remove: bool = False) -> dict[str, Any]:
        response = await self._post({"jobs": [], "decisions": [], "people": [], "idea": idea, "forget_idea": remove})
        content, answer = _read_answer(response)
        if answer.problem in ("secret", "busy", "setup", "tab", "column"):
            raise _script_problem(answer)
        if answer.problem:
            raise _network("No confirmation from Google Docs")
        if answer.version == 1:
            raise SheetProblem("old_script", PLANNING_UPGRADE)
        if answer.version not in range(2, VERSION + 1):
            raise _network("Unexpected version from Google")
        return content

    async def _post(self, body: dict[str, Any]) -> httpx2.Response:
        body["secret"] = self._place.secret.get_secret_value()
        address = self._place.address.get_secret_value()
        if not is_address(address):
            raise SheetProblem("address", WRONG_ADDRESS)
        for _ in range(TRIES):
            try:
                async with asyncio.timeout(SECONDS):
                    return await self._http.post(address, json=body)
            except (TimeoutError, httpx2.TimeoutException):
                log.info("the sheet didn't answer within %.0f s", SECONDS)
            except httpx2.HTTPError:  # its own message may hold the address
                raise _network("No connection") from None
        raise _network("Google took too long to answer")


def _network(note: str) -> SheetProblem:
    return SheetProblem("network", f"{note}. Check this server's internet connection.")


WRONG_ADDRESS = (
    f"The address in {ADDRESS} isn't a web app's. In Apps Script, open Deploy > Manage deployments and copy the "
    "address under Web app. It starts with https://script.google.com/macros/s/ and ends with /exec."
)
PRIVATE = (
    "Google asks for a sign-in. In Apps Script, open Deploy > Manage deployments, click the pencil, set Who has access "
    "to Anyone, and click Deploy. If it asks, allow the access."
)
NEW_VERSION = "open Deploy > Manage deployments, click the pencil, choose New version under Version, and click Deploy."
PLANNING_UPGRADE = "The sheet's script can't save ideas yet. Run `buildberry tracker` and follow the upgrade steps."

UPGRADE = f"""\
There's a newer script for the sheet. Without it, decisions that people type into the tab Decisions aren't read.
To get it, open Extensions > Apps Script from the sheet, paste what `buildberry tracker --script` prints over the old
script and save it. Then {NEW_VERSION}"""


def _read_answer(response: httpx2.Response) -> tuple[dict[str, Any], _Answer]:
    try:
        content: dict[str, Any] = json.loads(response.content)
        answer = _Answer.model_validate(content)
    except (ValueError, ValidationError):
        raise _not_the_script(response) from None
    return content, answer


def _read(response: httpx2.Response) -> SheetAnswer:
    content, answer = _read_answer(response)
    if answer.problem:
        raise _script_problem(answer)
    if answer.version not in range(1, VERSION + 1):
        raise SheetProblem(
            "script",
            f"The sheet has another version of the script. Paste the new one over it, save it, then {NEW_VERSION}",
        )
    lists = {name.lower().replace(" ", "_"): values for name, values in content.get("lists", {}).items()}
    return SheetAnswer.model_validate({**content, "lists": lists})


def _not_the_script(response: httpx2.Response) -> SheetProblem:
    if response.url.host == "accounts.google.com" or response.status_code in (401, 403):
        return SheetProblem("private", PRIVATE)
    if response.status_code == 404:
        return SheetProblem("address", f"Google has no web app at that address any more. {WRONG_ADDRESS}")
    if response.status_code == 429 or response.status_code >= 500:
        return SheetProblem("network", f"Google answered with error {response.status_code}. It's tried again.")
    return SheetProblem(
        "script", f"Google showed a page in place of the script's answer. In Apps Script, {NEW_VERSION}"
    )


def _script_problem(answer: _Answer) -> SheetProblem:
    match answer.problem:
        case "secret":
            return SheetProblem(
                "secret",
                "The secret in the sheet's script is another one than this program's. Paste the script from "
                f"`buildberry tracker` over the old one, save it, then {NEW_VERSION}",
            )
        case "busy":
            return SheetProblem("busy", "The sheet is still busy with something else. It's tried again.")
        case "setup":
            return SheetProblem(
                "setup", "The sheet isn't laid out yet. In Apps Script, choose `setup` next to Debug and click Run."
            )
        case "tab":
            return SheetProblem(
                "setup",
                f"The tab {answer.note} is gone. Bring it back with Edit > Undo or File > Version history, or run "
                "`setup` in Apps Script again for a new one.",
            )
        case "column":
            return SheetProblem(
                "setup", f"The sheet has no column {answer.note} any more. Give the column its old name back."
            )
        case _:
            return SheetProblem("script", f"The script in the sheet stopped with an error: {answer.note}")
