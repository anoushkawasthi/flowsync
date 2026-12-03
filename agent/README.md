# The meeting agent

The Python program behind BuildBerry. It hears a meeting, proposes cards for the board, writes the record of each final decision, raises the agent's hand, answers when it's spoken to, and checks pull requests. It also keeps the meetings and decisions and serves the pages in `site/`, so everything is at one address.

## Run it

You need macOS or Linux and [uv](https://docs.astral.sh/uv/). On Windows, use [WSL](https://learn.microsoft.com/windows/wsl/install). uv gets Python 3.12 and the packages by itself. For the pages, build `site/` once, as `site/README.md` says.

```sh
uv run buildberry play-sample
```

This plays a short made-up meeting into the board, with no keys. It prints the address to open.

For a real meeting, put the keys into the file `.env` in this folder:

```sh
BUILDBERRY_CLAUDE_KEY=...
BUILDBERRY_SONIOX_KEY=...
BUILDBERRY_SARVAM_KEY=...
```

Claude writes the notes, the records and the answers. Soniox turns the sound into text, and Sarvam is the agent's voice. Then:

```sh
uv run buildberry ready
uv run buildberry start
```

`ready` says whether everything is there for a meeting, and how to fix what isn't. `start` runs the program at http://127.0.0.1:8790, and the first page there starts a meeting.

## Commands

`uv run buildberry` lists them, and `uv run buildberry <command> --help` says more about one.

| Command | What it does |
|---|---|
| `start` | Runs the program: the live board, the saved meetings and the site |
| `play-sample` | Plays the sample meeting into the board, with no keys |
| `ready` | Says whether everything is there for a meeting, and how to fix what isn't |
| `listen` | Plays a recorded meeting into the program, as if it were live |
| `room` | Starts or stops the meeting room, which is the agent's browser for Google Meet |
| `bridge` | Carries the sound between a browser in a Google Meet call and the program. The meeting room runs it by itself |
| `tracker` | Sets up the Google Sheet that the team's jobs and decisions go into, and checks that it works |
| `check-pr` | Checks a pull request against the team's decisions, and comments once if it goes against one |
| `look-up` | Looks up the project's progress on GitHub, or the jobs from saved meetings |
| `traces` | Shows what Claude was asked, what went wrong and what it cost |
| `timings` | Shows how long people waited for the agent's answers |
| `label`, `score` | Make the spreadsheet in which people write what the agent should have understood, and count how often it was right |
| `compare-hearing` | Plays a recording to both speech services and prints how well each one hears it |
| `contracts` | Writes the JSON and TypeScript files in `contracts/` |
| `make-dialogue` | Makes the test dialogue's sound, with two computer voices |

## What to switch on

Each of these is off until it's set up.

| For | Do this |
|---|---|
| Decisions in the project's repo | Write the repo's address into `settings/project.toml`, and the branch if it isn't `main`. The branch has to exist already, git on this server needs `user.name` and `user.email`, and its git login has to be allowed to push there. Each final decision is then pushed as `.buildberry/decisions/<id>.json`. The file leaves out the sound, and the names said in the team's meetings are taken out of it |
| The team's Google Sheet | Run `uv run buildberry tracker`. It prints the script to paste into a new sheet, and the steps |
| Google Meet | Run `uv run buildberry room start`. It needs Docker, and `deploy/meet/README.md` has the rest |
| Pages on other devices | Put https in front of the program, and write that address into `pages` in `settings/hub.toml` |
| The pull request check | Add the Action to the project, as `pr-check/README.md` says |

## Settings, keys and private files

- **Settings** are in `settings/`, one file for each feature. An environment variable wins over the file: `BUILDBERRY_HUB_PORT=9000` sets `port` in `hub.toml`.
- **Keys** come from the environment or from `.env` in this folder, which git ignores.
- **Prompts** are in `prompts/<job>/`, one file for each version. `settings/claude.toml` says which model does each job, and the most that may be spent in US dollars.
- **Private files** are the voices, the text of meetings and what Claude was sent. They're in `~/buildberry-data`, or in the folder that `BUILDBERRY_DATA` names, and never in the repo.

## How it's built

The code is in `src/buildberry/`. Each feature is a folder there, and the ones with a `part.py` run during `buildberry start`. They talk to each other through messages on a bus (`bus.py`), in the patterns of `contracts/`.

| Folder | What it does |
|---|---|
| `hub/` | Keeps the meetings and decisions, serves the pages, and is the only part that changes a meeting |
| `sound/` | Takes in a meeting's sound from the table, a Google Meet call or a recording, and saves it |
| `hearing/` | Turns the sound into live text, with Soniox or Sarvam |
| `notes/` | Turns the talk into cards, asks "final, or just an idea?", and writes the decision records |
| `called/`, `answer/` | Know when the agent is spoken to, and answer from the records, the board and the talk. How the project is going and who has which job is looked up on GitHub and in the saved meetings |
| `voice/` | Speaks the answers |
| `hand/` | Raises the agent's hand when the talk goes against a decision |
| `conflicts/` | Asks what to do when a new final decision goes against an older one |
| `judge/` | Tells whether a statement or a code change goes against a decision |
| `moments/` | Cuts the voice clip of each decision, and deletes sound and text that are too old |
| `publish/` | Saves the decisions in the project's repo |
| `tracker/` | Keeps the team's Google Sheet the same as the board |
| `prcheck/` | The pull request check |
| `lookups/` | Reads the project's progress from GitHub, and the jobs from saved meetings |
| `claude/` | The one way to call Claude: the limit on money, the checks on each reply, and the traces |
| `scores/` | Counts what the agent got right in meetings that people have labelled |
| `contracts/` | The models that the files in the repo's `contracts/` are made from |
| `commands/` | One file for each command |

A new command, part, group of web addresses or settings file is found by its name. `discover.py` says how.

## Tests

```sh
../scripts/check agent notes hand   # the lint, the types, and the tests in these folders of tests/
```

Without folder names, it runs every test. The tests use saved replies and made-up services, so they need no keys and no network. The ones in `tests/whole` save decisions in a made-up repo, so git has to know your name and email. `tests/whole/README.md` describes a whole made-up meeting that goes through all the parts together.
