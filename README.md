# BuildBerry

BuildBerry sits in a team's meeting and keeps what the team decides. Nova, its meeting agent, listens to the talk and puts each decision, idea, job and open question on a live board. A decision is final only when a person says so. Each final decision can also be saved as a small file in the project's own repo, and a check on pull requests comments when a code change goes against one.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/board-dark.png">
  <img src="docs/board-light.png" alt="The live board in the sample meeting. Nova's hand is up, because GraphQL for the order history goes against the earlier decision to use REST for the API.">
</picture>

The board in the made-up sample meeting. The team is about to use GraphQL, which goes against a decision from an earlier meeting, so Nova has raised its hand.

## What it does

1. **It listens.** A meeting starts on the board's first page: at the table through the page's microphone, in a Google Meet call that Nova joins from its own browser, or from a recording. A speech service turns the sound into text.
2. **It takes notes.** Claude reads the text and proposes cards for the board. Under a decision the board asks *Final, or just an idea?*, and a person answers.
3. **It keeps the decision.** A final decision gets a record: what was chosen, why, what was turned down, and the moment it was said, to hear again. Two things are optional and off at first. One saves part of the record as `.buildberry/decisions/<id>.json` in the project's repo. That part leaves out the sound, and the names said in the team's meetings are taken out of it. It needs a branch that already exists, a Git name and email on the server, and the right to push there. The other puts the jobs and decisions into the team's Google Sheet. [`agent/README.md`](agent/README.md) says how to switch them on.
4. **It speaks up.** When the talk goes against a final decision and nobody notices, Nova raises its hand and waits to be called on. When a new decision clashes with an older one, the board asks *Replace, keep both, or cancel?* Anybody can ask Nova a question by its name. It answers from the team's records, and it looks up how the project is going on GitHub and who has which job.
5. **It checks the code.** BuildBerry Review reads a pull request and leaves one comment when the change goes against a decision. It never blocks a merge. BuildBerry for VS Code lists the decisions beside the files they cover, and lets coding agents read them.

## How the parts fit together

```mermaid
flowchart TD
    table["<b>At the table</b><br/>the board's microphone"]
    meet["<b>In a Google Meet call</b><br/>the meeting room"]
    recording["<b>From a recording</b>"]

    nova["<b>Nova</b>, the meeting agent<br/>hears, takes notes,<br/>raises its hand, answers"]
    board["<b>BuildBerry Board</b><br/>the live board<br/>and the decision pages"]
    chrome["<b>BuildBerry for Chrome</b><br/>the board beside the call"]
    files["<b>The saved decisions</b><br/>.buildberry/decisions/<br/>in the project's repo"]
    sheet["<b>The team's Google Sheet</b><br/>a row for each job<br/>and each decision"]
    review["<b>BuildBerry Review</b><br/>comments on a pull request<br/>that goes against one"]
    vscode["<b>BuildBerry for VS Code</b><br/>shows them beside the code,<br/>to people and coding agents"]

    table --> nova
    meet -- "the meeting's sound" --> nova
    recording --> nova
    nova <-- "cards and questions,<br/>people's answers" --> board
    board --> chrome
    nova -. "optional: a file for<br/>each final decision" .-> files
    nova <-. "optional: rows,<br/>and what people tick" .-> sheet
    files --> review
    files --> vscode
```

Nova is one program, and it serves the board from its own address. The pull request check and the VS Code extension read the saved files, so they work without Nova running.

## Run the sample meeting

The sample is a short made-up meeting of three people about order tracking. It plays into the real board and needs no keys.

You need macOS or Linux, [Git](https://git-scm.com), [Node.js](https://nodejs.org) 22 and [uv](https://docs.astral.sh/uv/). uv gets the right Python by itself. On Windows, use [WSL](https://learn.microsoft.com/windows/wsl/install).

```sh
git clone https://github.com/anoushkawasthi/buildberry.git
cd buildberry/site
npm ci
npm run build
cd ../agent
uv run buildberry play-sample
```

It prints `BuildBerry is at http://127.0.0.1:8790`. Open http://127.0.0.1:8790/board and watch. The meeting starts after three seconds and takes a little over two minutes. Nothing has to be pressed: the sample answers the board's questions itself.

When it's over, http://127.0.0.1:8790/decisions has the decisions on a map, and http://127.0.0.1:8790/tour tells the story of one decision as you scroll.

Press Ctrl+C to stop. What the sample made is deleted.

This is the whole sample meeting, at twice its speed:

![The board during the sample meeting: cards appear as the three people talk, a decision becomes final, Nova answers a question and raises its hand.](docs/sample-meeting.gif)

**If the port is taken,** choose another:

```sh
BUILDBERRY_HUB_PORT=8795 uv run buildberry play-sample
```

## A real meeting

A real meeting needs three keys in the file `agent/.env`:

```sh
BUILDBERRY_CLAUDE_KEY=...
BUILDBERRY_SONIOX_KEY=...
BUILDBERRY_SARVAM_KEY=...
```

Claude writes the notes, the records and the answers. Soniox turns the sound into text, and Sarvam is Nova's voice. Then, in the folder `agent`:

```sh
uv run buildberry ready
uv run buildberry start
```

`ready` says what's there and how to fix what isn't. `start` runs the program, and the board's first page starts a meeting. [`agent/README.md`](agent/README.md) has the rest: the settings, the project's repo, the Google Sheet and Google Meet.

## The parts

| Folder | What it is |
|---|---|
| [`agent/`](agent/README.md) | Nova, the meeting agent. One Python program that hears the meeting, keeps the meetings and decisions, serves the board and checks pull requests |
| [`site/`](site/README.md) | BuildBerry Board, the decision site: the pages that start a meeting and show the live board, every decision on a map, and one decision with its voice clip |
| [`contracts/`](contracts/README.md) | The shared patterns: everything one part hands to another, the names people see, and the sample meeting |
| [`pr-check/`](pr-check/README.md) | BuildBerry Review, the pull request check, as a GitHub Action |
| [`vscode/`](vscode/README.md) | BuildBerry for VS Code: the decisions beside the code, and a local server that lets coding agents read them |
| [`chrome/`](chrome/README.md) | BuildBerry for Chrome: the board in Chrome's side panel, beside a Google Meet call |
| [`deploy/meet/`](deploy/meet/README.md) | The meeting room: Nova's own Chrome in a container, which joins a Google Meet call. The add-on that presses Meet's buttons for it is in `meet-helper/` |
| [`demo-project/`](demo-project/README.md) | A small order tracker with its own tests, as a project to try BuildBerry on |
| [`design/`](design/look/README.md) | The logo, and the look that the pages are built from |

`scripts/check site` runs the lint, the types, the tests and the build of one part. The other parts it knows are `contracts`, `agent`, `vscode`, `chrome` and `meet-helper`.

## The earlier product

The folders `frontend/`, `extension/`, `mcp-server/`, `infra/` and `DOCUMENTATION/` belong to FlowSync, the product this repo began with: a shared memory for coding agents, built on AWS. BuildBerry doesn't use them, and the repo still has FlowSync's name.
