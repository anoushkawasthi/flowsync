# The site

The pages people see during and after a meeting. It's a static Next.js build that the Python program in `agent/` serves from its own address, so there's no server here.

| Page | What it's for |
|---|---|
| `/` | Start a meeting at the table, in Google Meet or from a recording, with a check of what it needs. Past meetings are beside it |
| `/meet?call=<link>` | Bring the agent into that Google Meet call with one press, see how far it is, and go on to the board. It's made for a panel beside the call, about 400 px wide |
| `/board` | The live board: one large thing at a time, what the agent is doing, and every item in its numbered place |
| `/board?meeting=<id>` | The board of a past meeting. With `&card=<id>`, it opens at that card and marks it for a moment |
| `/decisions` | Every decision on a map: a column for each meeting, a row for each area, and lines for what replaced, depends on or conflicts with what. It's also a list, which is what a phone opens. The search goes through both |
| `/decision?id=<id>` | One decision: the choice, the reason, what was turned down, its conditions, owner and history, the exact words and the voice |
| `/tour` | What the product does, for somebody new: the story of one made-up decision, told by scrolling, from the talk to the pull request. It needs no meeting |

## Run it

You need macOS or Linux, [Node.js](https://nodejs.org) 22 and [uv](https://docs.astral.sh/uv/). On Windows, use [WSL](https://learn.microsoft.com/windows/wsl/install).

```sh
npm ci && npm run build
cd ../agent && uv run buildberry play-sample
```

Then open the address it prints, and go to `/board`. It plays a short made-up meeting into the board and needs no keys.

To work on the pages, keep a program running in one terminal and start the site in a second one. The program has to know the site's address, because it refuses pages from any other:

```sh
BUILDBERRY_HUB_PAGES=http://localhost:3000 uv run --project ../agent python tests/program.py --from-page
npm run dev
```

`tests/program.py` is the real program with the sample meeting and a scripted agent that answers *Ask*, *Call on* and *Stop*. With `--from-page` the meeting begins when a page starts one, and that page's microphone opens, but the words are the sample's. `--until question` (or `clash`, `hand`, `speaking`, `end`) goes there at once, and `--speed 0` stays there. `--call in_call` adds a made-up meeting room, so a page can bring the agent into a call. `--call refused` (or `signed_out`, `not_let_in`, `wrong_link`, `no_room`) goes wrong that way first, and `--call asking` waits to be let in. After `refused`, `signed_out`, `not_let_in` or `wrong_link`, the next try gets in. `--clash` makes up a new decision that goes against the sample's polling, so the board asks *Replace, keep both, or cancel?*. `BUILDBERRY_PROGRAM` names the program's address if it isn't `http://127.0.0.1:8790`.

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

## A call in Google Meet

`/meet` and the Google Meet place on Start ask for the same: the call's link, such as `https://meet.google.com/abc-defg-hij`, and who's there. After *Everyone agreed, start* the agent's own browser opens that call and asks to join. The page says how far it is, and the meeting starts once the agent is in. If it can't get in, the page says why and what to do.

A call whose meeting is on already goes straight to its board, and only one meeting can be on at a time. The page's microphone isn't used. On Start, a small link opens the agent's browser, for joining a call by hand. `deploy/meet/README.md` describes the room that browser is in.

The site's pages can be put into a frame by a browser extension's page or by each other, and by no other site.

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
| `src/components/call/call.ts` | What a page shows about a call: the form, the way in, what went wrong, or the board. No drawing |
| `src/components/decisions/decisions.ts` | What the decision pages show: the ties, the areas, the search, the talk around the words, and why there's no voice. No drawing |
| `src/components/decisions/plan.ts` | Where everything on the map goes, and the way each line takes |
| `src/components/tour/story.ts` | What the tour tells: its scenes, the steps in each, and the made-up decision. No drawing |
| `src/components/board/moves.tsx`, `src/components/decisions/moves.tsx`, `src/components/tour/moves.tsx`, `src/lib/motion.ts` | What moves when one scene becomes the next |
| `src/app/style.css` | The look from `design/look/`. `controls.css` has what the pages need beyond it |

The messages and the names people see come from `contracts/`.

`../scripts/check site` runs the lint, types, tests and build. `../scripts/check site board` runs only the board's tests. One of them starts the program, so `uv` has to be installed.

The typeface and the icons have their licences in `licences/`.
