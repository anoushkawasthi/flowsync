"""Set up the Google Sheet that the team's jobs and decisions go into, and check that it works.

It prints the script to paste into a new sheet, and the steps. The script holds a secret. If there's none yet, a new one
is made and kept in `agent/.env`, so it's the same script each time.
"""

import asyncio
import os
import secrets
import sys
import time
from typing import Annotated

import typer
from pydantic import SecretStr

from buildberry.brand import brand
from buildberry.tracker.sheet import (
    ADDRESS,
    SECRET,
    WRONG_ADDRESS,
    Link,
    Lists,
    Place,
    Row,
    Sheet,
    SheetProblem,
    env_file,
    from_env,
    is_address,
    script,
)

STEPS = """\
The team's sheet, in about 5 minutes. You need a Google account and a browser on a computer.

1. Make the sheet. Open https://sheets.new and give it a name, such as "Our jobs".

2. Open its script editor. In the sheet's menu, click Extensions > Apps Script. A new page opens with a few lines of
   code. Click the name "Untitled project" at the top and call it {product}.

3. Paste the script. Click into the code, select all of it (Ctrl+A, on a Mac Cmd+A) and delete it. Copy everything
   between the two lines of === above this text, and paste it there. Save it (Ctrl+S, on a Mac Cmd+S).
   If that's too long to select here, this prints only the script, so you can send it to a file or the clipboard:
       uv run buildberry tracker --script

4. Run `setup`. In the bar above the code, next to Debug, choose "setup" in the list of names, then click Run.
   Google asks for your permission, once:
     - "Authorization required": click Review permissions, and choose your account.
     - "Google hasn't verified this app": Google shows this for every script that it hasn't looked at itself. This one
       is your own copy, and it can only open this one sheet. Click Advanced, then "Go to {product} (unsafe)".
     - Google lists what the script may do. If there are boxes, tick them all. Click Continue or Allow.
   When "The sheet is ready" shows under the code, look at the sheet: it has the tabs Jobs, Decisions and Lists.

5. Put it online, so {product} can reach it. At the top right, click Deploy > New deployment. Click the gear next to
   "Select type" and choose Web app. Then set:
     - Execute as: Me
     - Who has access: Anyone (not "Anyone with Google account")
   Click Deploy. If Google asks for your permission again, give it as in step 4. "Anyone" is needed because {product}
   has no Google account. The script does nothing for somebody who doesn't have the secret in it, so don't share it.

6. Copy the address under "Web app" with its Copy button. It ends with /exec. Then run this, and paste the address when
   it asks:
       uv run buildberry tracker --check

7. Fill in the tab Lists: your products and your teams, one in each cell below the heading. The dropdowns show them, and
   {product} picks only from them. People are added by themselves.

8. Start {product} again. From now on, jobs and decisions show up in the sheet while you talk.

Good to know:
  - What you change in the sheet stays as you wrote it. Ticking Done marks the job as done on the board too.
  - You can sort, filter and move rows, move columns, and add your own columns. Keep the names of the columns.
  - For rounder dropdowns: click a cell with one, then Data > Data validation, click the rule, Advanced options, Chip.
"""

TEST = Row(
    id="test/check",
    cells={
        "Task": "=1+1",  # it has to stay text
        "Priority": "P1",
        "Due date": "2026-12-31",
        "Remarks": Link(text="A test. It's removed again.", url="https://example.com"),
    },
    done=True,
)


def run(
    check: Annotated[bool, typer.Option("--check", help="Write a test row into the sheet, and remove it.")] = False,
    only_script: Annotated[bool, typer.Option("--script", help="Print only the script to paste.")] = False,
) -> None:
    secret = from_env(SECRET) or _keep(SECRET, secrets.token_urlsafe(32))
    if check:
        _check(secret)
    elif only_script:
        print(script(secret), end="")
    else:
        line = "=" * 100
        print(f"{line}\n{script(secret)}{line}\n\n{STEPS.format(product=brand().product.name)}", end="")


def _check(secret: str) -> None:
    address = from_env(ADDRESS)
    is_new = not address
    if is_new:
        if not sys.stdin.isatty():
            raise SystemExit(f"No sheet is connected. Write {ADDRESS}=<the web app's address> into {env_file()}.")
        address = input("Paste the web app's address: ").strip()
    if not is_address(address):
        raise SystemExit(WRONG_ADDRESS)
    print("Writing a test row, reading it back and removing it. That can take half a minute.")
    problem: SheetProblem | None = None
    lists = Lists()
    try:
        lists = asyncio.run(_try(Place(address=SecretStr(address), secret=SecretStr(secret))))
    except SheetProblem as error:
        problem = error
    if is_new and not (problem and problem.kind == "address"):
        _keep(ADDRESS, address)
        print(f"The address is kept in {env_file()}.")
    if problem:
        raise SystemExit(f"It doesn't work yet. {problem}")
    print("The sheet works.")
    if empty := [name for name, values in (("Product", lists.product), ("Team", lists.team)) if not values]:
        print(f"The tab Lists has nothing under {' and '.join(empty)} yet, so those cells stay blank.")


async def _try(place: Place) -> Lists:
    def now() -> int:
        return time.time_ns() // 1_000_000

    async with Sheet(place) as sheet:
        await sheet.send(now(), forget_tests=True)  # what an earlier check may have left
        try:
            answer = await sheet.send(now(), (TEST,), read=TEST.id)
        finally:
            after = await sheet.send(now(), forget_tests=True, read=TEST.id)
    if answer.row is None or after.row is not None:
        what = "didn't keep" if answer.row is None else "didn't remove"
        raise SheetProblem("script", f"The sheet {what} the test row. Is the tab Jobs protected?")
    for name, cell in TEST.cells.items():
        wanted, found = cell.text if isinstance(cell, Link) else cell, answer.row.cells.get(name)
        if found is None:
            raise SheetProblem("setup", f"The tab Jobs has no column {name}. Give the column its old name back.")
        if found != wanted:
            raise SheetProblem("setup", f'In the column {name}, "{wanted}" became "{found}".')
    if answer.row.done is not True:
        raise SheetProblem("setup", "The column Done has no checkbox that can be ticked.")
    return answer.lists


def _keep(name: str, value: str) -> str:
    """Write it into `agent/.env`, which only its owner can read, and leave the rest of the file as it is."""
    file = env_file().resolve()
    lines = file.read_text(encoding="utf-8").splitlines() if file.exists() else []
    lines = [line for line in lines if line.partition("=")[0].strip() != name]
    new = file.with_name(f"{file.name}.new")
    new.unlink(missing_ok=True)
    with os.fdopen(os.open(new, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf-8") as out:
        out.write("\n".join([*lines, f"{name}={value}", ""]))
    os.replace(new, file)
    return value
