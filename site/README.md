# The site

The pages people see during and after a meeting. It's a static Next.js build that the Python program in `agent/` serves from its own address, so there's no server here.

| Page | What it's for |
|---|---|
| `/` | Start a meeting at the table or from a recording, with a check of what it needs. Past meetings are beside it |
| `/board` | The live board: one large thing at a time, what the agent is doing, and every item in its numbered place |
| `/board?meeting=<id>` | The board of a past meeting |

## Run it

```sh
npm ci && npm run build
cd ../agent && uv run buildberry play-sample
```

Then open the address it prints. It plays a short made-up meeting into the board and needs no keys.

To work on the pages, keep a program running and start the site beside it. The program has to know the site's address, because it refuses pages from any other:

```sh
BUILDBERRY_HUB_PAGES=http://localhost:3000 uv run --project ../agent python tests/program.py --from-page
npm run dev
```

`tests/program.py` is the real program with the sample meeting and a scripted agent that answers *Ask*, *Call on* and *Stop*. With `--from-page` the meeting begins when a page starts one. `--until question` (or `hand`, `speaking`, `end`) goes there at once, and `--speed 0` stays there. `BUILDBERRY_PROGRAM` names the program's address if it isn't `http://127.0.0.1:8790`.

## How it's built

| Where | What |
|---|---|
| `src/lib/live.ts` | Everything a page knows about the meeting, and how each message from the program changes it |
| `src/lib/connection.ts` | The line to the program. It opens again by itself and then gets everything there is to show |
| `src/components/board/scene.ts` | What the board shows, worked out from that. No drawing |
| `src/components/board/moves.tsx`, `src/lib/motion.ts` | What moves when one scene becomes the next |
| `src/app/style.css` | The look from `design/look/`. `controls.css` has what the pages need beyond it |

The messages and the names people see come from `contracts/`.

`../scripts/check site` runs the lint, types, tests and build. `../scripts/check site board` runs only the board's tests. One of them starts the program, so `uv` has to be installed.

The typeface and the icons have their licences in `licences/`.
