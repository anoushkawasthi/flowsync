# The test dialogue

A short made-up meeting in Hindi-English between two people, with its right answers. It comes in two versions:

- `corrected`: they nearly move the login sessions to Redis, then remember that they decided against it.
- `not_corrected`: nobody remembers, and the talk moves on. The sound ends with half a minute of silence, so the agent has time to raise its hand.

| File | What's in it |
|---|---|
| `dialogue.json` | The lines, and under `answers` what should come of them: the cards, the lines that call the agent, and the talk that goes against a decision. `only_in` names the version something belongs to, or is `null` for both |
| `<version>.ogg` | The same as sound, in two computer voices |
| `<version>.times.json` | When each line starts and ends in the sound, in milliseconds, and the name the voices call the agent by |
| `say.json` | How the computer voices should say Hindi words (in ITRANS spelling) and English terms |

`{agent}` in the text is the agent's name from `contracts/brand.json`. It's filled in whenever the dialogue is read, so the text always has the current name. The sound has it after the sound is made again:

```sh
cd agent && uv run --with kokoro-onnx==0.6.1 buildberry make-dialogue
```

To play it into the program as if it were a live meeting:

```sh
cd agent && uv run buildberry listen --recording ../contracts/samples/dialogue/corrected.ogg
```

In Python, `buildberry.hearing.dialogue` reads all of it.

The voices are [Kokoro-82M](https://huggingface.co/hexgrad/Kokoro-82M), under the Apache 2.0 licence.
