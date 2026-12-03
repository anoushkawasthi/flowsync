# A whole meeting

A made-up meeting of three students about a ride sharing app, in Hindi and English. It goes through all the parts of the
program together, and what comes out is compared with what should.

| File | What it is |
|---|---|
| `meeting.json` | The lines, two decisions from an earlier meeting, and the right answers: the cards, the calls, the hand, and what isn't a decision |
| `meeting.ogg`, `meeting.times.json` | The lines spoken by computer voices, and where each one is in the file |
| `say.json` | How the voices should say some words |
| `heard.json` | What Soniox made of the sound in a real run |
| `replies/` | Claude's replies to what's in `heard.json` |

## With saved replies

`test_whole.py` plays `heard.json` through the hub, the notes, the agent, its hand, its voice, the clips and a repo for
the decisions. It needs no key and no network, and takes about 5 seconds.

    cd agent
    uv run pytest tests/whole
    uv run python -m tests.whole.play                 # shows everything that came out
    uv run python -m tests.whole.play --real --save   # asks Claude again and saves its replies, for about $0.20

When a prompt changes, the saved replies to it aren't found any more. Delete `replies/` and save them again.

## With the real services

    uv run python -m tests.whole.run <folder>
    uv run python -m tests.whole.report <folder>

The first command starts `buildberry start` with its own data in `<folder>` and sends it `meeting.ogg` as a microphone
would. It also plays the agent's voice, lets a little of it back into the microphone, answers "Final?", and calls on the
hand by voice. It takes about 5 minutes, uses Soniox, Claude and Sarvam, and costs about $0.20 of Claude credit. The
second command prints a table with the right answers next to what came out.

`uv run --with kokoro-onnx==0.6.1 python -m tests.whole.make_sound` makes the sound again after a line has changed.
