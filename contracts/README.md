# The shared patterns

Everything that one part of BuildBerry hands to another is described here: the decision record, the board and its steps, the messages between the program and its pages, the way into a Google Meet call, the meeting's sound, and the pull request check.

The Python models in `agent/src/buildberry/contracts/` are the source, and each field is explained there. The `*.schema.json` files and `ts/index.ts` are made from them. After changing a model:

```sh
cd contracts && npm ci   # once, for the TypeScript part
cd ../agent && uv run buildberry contracts
```

`scripts/check contracts` fails if they're out of date.

| File | What it's for |
|---|---|
| `brand.json` | The names people see and their plain labels. Text for people takes them from here |
| `<name>.schema.json` | JSON patterns. Each one is under `$defs`, by name |
| `ts/index.ts` | The same as TypeScript types, with the names and the numbers of the sound format |
| `samples/meeting/` | A short made-up meeting: its talk, steps, events, the pages' requests, the final board and the decisions |
| `samples/dialogue/` | A made-up meeting in Hindi-English as text and as sound, with its right answers |
| `samples/other-*.json` | The messages that don't come up in that meeting |
| `samples/call.json` | What a page asks for to bring the agent into a Google Meet call, and how far that is, in order |
| `samples/sound.json` | The messages of one sound connection, in order |
| `samples/pull-requests.json` | What goes into the pull request check and what comes out |

From TypeScript, add this folder as a package with `npm install file:../contracts`:

```ts
import { brand, type ToPage } from "@buildberry/contracts";
```
