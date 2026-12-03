# The meeting room

The agent takes part in a Google Meet call from an ordinary Chrome that runs in a container on the server. A person signs in and joins the call through a private web page. The program never signs in, clicks in Meet or reads its page. It only hears the call and speaks into it.

```
people in the call ─► Chrome ─► speaker ────► bridge ─► program at 127.0.0.1:8790
people in the call ◄─ Chrome ◄─ microphone ◄─ bridge ◄─ (the same /api/sound as a page at the table)
```

The speaker and the microphone are two made-up devices with nothing between them, so the agent can't hear itself.

## Use

Run these in the folder `agent`:

| Command | What it does |
|---|---|
| `uv run buildberry room start` | Builds the room and starts it. The first time takes a few minutes |
| `uv run buildberry room link` | Prints the private view's address with the password. Use it where nobody else sees the screen |
| `uv run buildberry room restart` | Closes everything in it and starts again, also in the middle of a meeting |
| `uv run buildberry room stop` | Takes the container away. The sign-in stays |
| `uv run buildberry ready` | Says whether the room runs and the call's sound comes and goes, and how to fix it |

**The first time**

1. Start the room, and open the address that `link` prints. From another computer, see below.
2. In the agent's browser, sign in to the agent's Google account. It's still signed in after a restart.

**For each meeting**

1. Open the private view. Click the browser's address bar, type the meeting's link into the field on the right and press **Type**. Then press Enter in the browser.
2. Click **Join**. The microphone is allowed already, and there's no camera. In Meet's video settings, choose to receive as little video as it offers, because that's what keeps the server busy.
3. **Play a test sound into the call** lets people say whether they hear the agent.
4. Start the meeting on the site with **Google Meet**. The bridge follows the board, so the agent hears the call from then on.

When the room or the bridge starts again during a meeting, the meeting goes on and the board marks the gap. After `restart`, Chrome opens Meet's first page, so somebody has to join the call again.

## Opening it from another computer

The private view listens only on the server itself. This puts https in front of it, for the devices in the server's Tailscale network and nobody else:

```
tailscale serve --bg --https=8443 http://127.0.0.1:8791
```

Then write the address it gives into `room_page` in `agent/settings/sound.toml`, such as `https://name.example.ts.net:8443`. `tailscale serve --https=8443 off` takes it away again.

Without Tailscale, `ssh -L 8791:127.0.0.1:8791 <server>` makes the page open at `http://localhost:8791`.

## How it's kept private

- `~/buildberry-data/room` holds the Chrome profile, the password and what the bridge has to remember. Only the owner can open them. The password is made the first time. To change it, delete the file `password`, then stop and start the room.
- Passwords are tried one at a time. Each wrong one makes the next wait longer, up to 30 seconds.
- The container is on the server's own network, because the program listens only there. All it opens is the private view, on 127.0.0.1. The screen, the sound and Chrome's parts talk through files that only the container has.
- Chrome's own sandbox is on. `seccomp.json` is Docker's list plus the three calls that the sandbox needs.
- `room/policy.json` is what Chrome is told. It allows the microphone only for Google Meet, saves no passwords, and uses only the server's main network for calls, not those of its containers.

## Limits

Three processor threads, 3 GB of memory and no swap, in `deploy/compose.yml`. If the server runs out of memory, Linux stops the room before other programs. `ROOM_THREADS` picks other threads than 1 to 3.

## Versions

`Dockerfile` fixes Debian to one day, Chrome to one version and the remote view to one release, each with its checksum. `requirements.txt` has the Python packages, the same versions as in `agent/uv.lock`. For a newer Chrome, put its version and SHA256 from [Google's list](https://dl.google.com/linux/chrome/deb/dists/stable/main/binary-amd64/Packages) into the `Dockerfile`.

## Tests

`agent/tests/live/test_bridge.py` runs the bridge against the real program, with made-up devices. `test_call.py` runs the whole room: a page in its Chrome behaves like a call, and the test dialogue is what people say in it.

```
BUILDBERRY_CALL=1 uv run pytest -s tests/live/test_call.py -k meeting
BUILDBERRY_CALL=1 BUILDBERRY_CALL_MINUTES=60 uv run pytest -s tests/live/test_call.py -k long
```
