# The site

The pages people see during and after a meeting. It's a static Next.js build that the Python program in `agent/` serves from its own address, so there's no server here.

| Page | What it's for |
|---|---|
| `/` | Start a meeting at the table, in Google Meet or from a recording, with a check of what it needs. Past meetings are beside it |
| `/board` | The live board: one large thing at a time, what the agent is doing, and every item in its numbered place |
| `/board?meeting=<id>` | The board of a past meeting |
| `/decisions` | Every decision on a map: a column for each meeting, a row for each area, and lines for what replaced, depends on or conflicts with what. It's also a list, which is what a phone opens. The search goes through both |
| `/decision?id=<id>` | One decision: the choice, the reason, what was turned down, its conditions, owner and history, the exact words and the voice |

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

`tests/program.py` is the real program with the sample meeting and a scripted agent that answers *Ask*, *Call on* and *Stop*. With `--from-page` the meeting begins when a page starts one, and that page's microphone opens, but the words are the sample's. `--until question` (or `hand`, `speaking`, `end`) goes there at once, and `--speed 0` stays there. `BUILDBERRY_PROGRAM` names the program's address if it isn't `http://127.0.0.1:8790`.

## Sound at the table

*Everyone agreed, start* opens the page's microphone and then starts the meeting. The microphone stays open when the page goes on to the board, where the bars of the agent's mark move with it. The browser only allows a microphone at an `https` address or on `localhost`.

When something is wrong, the board says it under the agent's name:

| What happened | What the board offers |
|---|---|
| The line to the program is lost | Nothing to press. The sound of up to 60 seconds is kept and sent when the line is back |
| The microphone is unplugged | It goes on by itself when there's one again |
| Another page has the microphone | *Use this one* takes it over |
| No page has it, as after a reload | *Use this one* opens it |
| The browser doesn't let the page make sound | A press anywhere on the page allows it |

A meeting in Google Meet doesn't use the page's microphone. The place is on Start while the meeting room works. A button there opens the agent's browser in that room, where somebody puts in the call's link and presses *Join* before the meeting starts. `deploy/meet/README.md` describes the room.

## The agent's mark

It shows what the agent does, so nobody has to read the word beside it:

| State | What it looks like |
|---|---|
| Listening | An open ring. The bars in it follow the microphone |
| Thinking | The ring is gone, and five balls go round in its place |
| Speaking | A wide, filled shape with rings around it. Its bars beat with each word that's heard |

One turns into the other in a single move. With *reduce motion* on, each state is a still picture. A raised hand, muted, paused and reconnecting are still too.

## How it's built

| Where | What |
|---|---|
| `src/lib/live.ts` | Everything a page knows about the meeting, and how each message from the program changes it |
| `src/lib/connection.ts` | The line to the program. It opens again by itself and then gets everything there is to show |
| `src/lib/sound/table.ts`, `src/lib/use-sound.tsx` | The microphone and speaker of a meeting at the table, one for all pages |
| `src/components/board/scene.ts` | What the board shows, worked out from that. No drawing |
| `src/components/board/mark.tsx` | The agent's mark while it listens, thinks and speaks |
| `src/components/decisions/decisions.ts` | What the decision pages show: the ties, the areas, the search, the talk around the words, and why there's no voice. No drawing |
| `src/components/decisions/plan.ts` | Where everything on the map goes, and the way each line takes |
| `src/components/board/moves.tsx`, `src/components/decisions/moves.tsx`, `src/lib/motion.ts` | What moves when one scene becomes the next |
| `src/app/style.css` | The look from `design/look/`. `controls.css` has what the pages need beyond it |

The messages and the names people see come from `contracts/`.

`../scripts/check site` runs the lint, types, tests and build. `../scripts/check site board` runs only the board's tests. One of them starts the program, so `uv` has to be installed.

The typeface and the icons have their licences in `licences/`.
