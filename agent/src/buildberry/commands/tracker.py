"""Set up the Google Sheet that the team's jobs and decisions go into, and check that it works.

It prints the script to paste into a new sheet, and the steps. The script holds a secret. If there's none yet, a new one
is made and kept in `agent/.env`, so it's the same script each time.
"""

import asyncio
import os
import secrets
import sys
import time
from contextlib import suppress
from datetime import date
from typing import Annotated

import typer
from pydantic import SecretStr

from buildberry.brand import brand
from buildberry.tracker.sheet import (
    ADDRESS,
    PLANNING_UPGRADE,
    SECRET,
    UPGRADE,
    VERSION,
    WRONG_ADDRESS,
    Link,
    Place,
    Row,
    Sheet,
    SheetAnswer,
    SheetProblem,
    env_file,
    from_env,
    is_address,
    manifest,
    script,
)

STEPS = """\
The team's sheet, in about 5 minutes. You need a Google account and a browser on a computer.

Already have the sheet? Upgrade it in place:
  1. Open Extensions > Apps Script from that sheet. Paste the new script over the old one and save it.
     Use the same tracker configuration so the secret stays the same.
     If ideas already go into the sheet's planning doc, leave out step 2 and go on with step 3.
  2. Paste the manifest as in step 3 below. Run `setup` again and allow the two new Drive permissions in step 4.
  3. Open Deploy > Manage deployments, select your existing web app, click the pencil, and choose New version.
     Keep Execute as: Me and Who has access: Anyone, then click Deploy. The web app's address stays the same.
  4. Run `uv run buildberry tracker --check` again. It checks both the sheet and the planning doc.

1. Make the sheet. Open https://sheets.new and give it a name, such as "Our jobs".

2. Open its script editor. In the sheet's menu, click Extensions > Apps Script. A new page opens with a few lines of
   code. Click the name "Untitled project" at the top and call it {product}.

3. Paste the script and manifest. Click into the code, select all of it (Ctrl+A, on a Mac Cmd+A) and delete it.
   Copy everything between the two lines of === above this text and paste it there. Save it (Ctrl+S or Cmd+S).
   If that's too long to select here, this prints only the script, so you can send it to a file or the clipboard:
       uv run buildberry tracker --script
   In Project Settings, tick Show "appsscript.json" manifest file in editor. Back in Editor, open appsscript.json.
   Paste the manifest printed by the command below and save. If you have other project settings, keep them and
   copy just the enabledAdvancedServices and oauthScopes from the new manifest into yours.
       uv run buildberry tracker --manifest

4. Run `setup`. In the bar above the code, next to Debug, choose "setup" in the list of names, then click Run.
   Google may ask for your permission:
     - "Authorization required": click Review permissions, and choose your account.
     - If you see "Google hasn't verified this app", make sure this is your own copy. Click Advanced, then
       "Go to {product} (unsafe)".
     - The sheet permission still applies to this sheet only. Google's two new Drive permissions are:
       "See, edit, create, and delete only the specific Google Drive files you use with this app"
       "View and manage metadata of files in your Google Drive"
       The script uses these to create and write its own Doc and put it beside this sheet. If Google shows boxes,
       tick them and click Allow (or Continue). Run `setup` again if it didn't finish after consent.
   When "The sheet and planning doc are ready" shows under the code, the sheet has Jobs, Decisions and Lists tabs,
   and the folder that holds the sheet also has a Google Doc with the sheet's name followed by " Planning".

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
  - To add a decision by hand, type it into a new row of the tab Decisions, with Why, Who and When if you like. Choose
    Final under State last. {product} then saves it like any other. What you change in that row later isn't read.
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
    check: Annotated[bool, typer.Option("--check", help="Write and remove a test row and a test idea.")] = False,
    only_script: Annotated[bool, typer.Option("--script", help="Print only the script to paste.")] = False,
    only_manifest: Annotated[bool, typer.Option("--manifest", help="Print the Apps Script manifest to paste.")] = False,
) -> None:
    if only_manifest:
        print(manifest(), end="")
        return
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
    print("Writing and removing a test row and a test idea. That can take a minute.")
    problem: SheetProblem | None = None
    try:
        answer, has_doc = asyncio.run(_try(Place(address=SecretStr(address), secret=SecretStr(secret))))
    except SheetProblem as error:
        problem = error
    if is_new and not (problem and problem.kind == "address"):
        _keep(ADDRESS, address)
        print(f"The address is kept in {env_file()}.")
    if problem:
        raise SystemExit(f"It doesn't work yet. {problem}")
    print("The sheet works.")
    print("The planning doc works. The test idea was removed." if has_doc else PLANNING_UPGRADE)
    if answer.version < VERSION:
        print(UPGRADE)
    lists = answer.lists
    if empty := [name for name, values in (("Product", lists.product), ("Team", lists.team)) if not values]:
        print(f"The tab Lists has nothing under {' and '.join(empty)} yet, so those cells stay blank.")


async def _try(place: Place) -> tuple[SheetAnswer, bool]:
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
        return answer, await _try_doc(sheet)


async def _try_doc(sheet: Sheet) -> bool:
    idea: dict[str, str | None] = {
        "id": "test/" + secrets.token_hex(8),
        "text": "A test idea. It is removed again.",
        "day": date.today().isoformat(),
    }
    try:
        await sheet.add_idea(idea)
    except SheetProblem as problem:
        if problem.kind == "old_script":
            return False
        if problem.kind == "network":
            with suppress(SheetProblem):
                await sheet.remove_test_idea(idea)
        raise
    if not await sheet.remove_test_idea(idea):
        raise SheetProblem("script", "The test idea was edited, so it was left in the planning doc.")
    return True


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
