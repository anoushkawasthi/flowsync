# BuildBerry's look

Open `index.html` in a browser. It needs no build step, server or network.

The page is quiet, and one block of strong colour appears when something needs an answer. This is the look to build from, for every BuildBerry page.

## Pages

| Address | Shows |
|---|---|
| `#start` | Start a meeting, and past meetings. `#start/no-microphone` is the blocked microphone |
| `#board` | The live board, asking "Final, or just an idea?" |
| `#board/hand` | The agent's hand is up |
| `#decision` | One decision with its voice clip. `#decision/no-clip` is after voices are deleted |
| `#decisions` | Every decision, as a map. `#decisions/list` is the list |

The board's other states are `#board/empty`, `talk`, `thinking`, `redis`, `speaking`, `said`, `muted`, `paused`, `reconnecting`, `catching-up`, `over` and `full` (12 items).

The page follows the computer's light or dark setting. Add `?theme=dark` or `?theme=light` before the `#` to choose.

**To watch the whole story:** open `#start` and press *Everyone agreed, start*, then *Skip ahead to 14:24*, *Final*, *Skip ahead to 14:37*, the black button that calls on the agent, *Open the decision* and *Decisions*. The *Skip ahead* links are for these pages only.

The people, meetings and decisions are made up. Voice clips show how playback looks and make no sound.

## Names

| Name | What it is |
|---|---|
| **BuildBerry** | The product |
| **BuildBerry Board** | The site, with the live board and every decision |
| **BuildBerry Review** | The pull request check |
| **BuildBerry for VS Code** | The VS Code extension |
| **The agent** | It joins the meeting. Its name is `AGENT`, the first line of `data.js`, and every page takes it from there |

## Files

| File | What it holds |
|---|---|
| `ux.md` | Who uses it, the journeys, the layouts, the meaning of each colour, and the motion |
| `research.md` | What other products do well, with links |
| `style.css` | Colours for light and dark at the top, then each screen |
| `views.js` | Every screen, from the page's state to HTML |
| `motion.js` | How things move |
| `app.js` | Addresses and buttons |
| `data.js` | The agent's name, at the top, and the made-up content |
| `marks/` | `buildberry.svg` for the product and all its parts, and `agent.svg` for the agent while it listens. On the board the agent's bars are drawn in `style.css`, because they change with its state |

`python3 design/look/check.py` checks that every file and address above exists, that nothing is loaded from the network, and that names are right.

## Licences

The typeface is Familjen Grotesk, under the SIL Open Font License. The icons are Phosphor, under the MIT licence. Both texts are in `licences/`. The two marks were drawn for BuildBerry.
