# The meeting room

The agent takes part in a Google Meet call from an ordinary Chrome that runs in a container on the server. Somebody asks for it on the site with the call's link, and the program opens that call there and presses Meet's *Join now* or *Ask to join*. Then it hears the call, speaks into it, and raises and lowers the agent's hand. It presses nothing else in Meet, and it never signs in: a person does that once, through a private web page. It also takes pictures of a screen that somebody shares, for the board's cards.

```
people in the call ─► Chrome ─► speaker ────► bridge ─► program at 127.0.0.1:8790
people in the call ◄─ Chrome ◄─ microphone ◄─ bridge ◄─ (the same /api/sound as a page at the table)
```

The speaker and the microphone are two made-up devices with nothing between them, so the agent can't hear itself.

## Use

The room needs [Docker](https://docs.docker.com/get-docker/) with Compose, on a linux/amd64 (x86-64) machine where Docker can use the host's network, such as a Linux server. The image installs Chrome for amd64, and the bridge reaches the program over the host's network. Run these in the folder `agent`:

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
3. Set the account's language to English, at `https://myaccount.google.com/language`. The buttons in Meet are found by their English names.

**For each meeting**

1. On the site, choose **Google Meet**, or open `/meet?call=<the call's link>`. Put in the call's link, read the sentence about recording aloud, and press the button.
2. If Meet asks in the call whether to let the agent in, press **Admit**. The page says when it's waiting for that.
3. The meeting starts by itself once the agent is in the call, and the page goes on to the board. The bridge follows the board, so the agent hears the call from then on.

The microphone is allowed already, and there's no camera. In Meet's video settings in the agent's browser, choose to receive as little video as it offers, because that's what keeps the server busy.

When the room or the bridge starts again during a meeting, the meeting goes on and the board marks the gap. After `restart`, Chrome opens Meet's first page, so somebody has to join the call again by hand.

**By hand**

Open the private view, put the call's link into a new tab of the agent's browser and click **Join**. **Play a test sound into the call** lets people say whether they hear the agent. Then start the meeting on the site with **Google Meet** and no link.

## Joining the call

A small add-on in the agent's Chrome opens the call and presses Meet's button. It's in `meet-helper/addon`.

```
page ─► program at 127.0.0.1:8790 ◄─ room/hand.py ◄─► add-on ─► Meet's button
```

- Only a link that is exactly `https://meet.google.com/` and a call's code, like `abc-defg-hij`, is opened. The program, `room/hand.py` and the add-on each check it. Everything else gets one plain line.
- It joins only the call that somebody has just asked for on a page, and only in the tab that it opened for that. A request that was stopped or went wrong isn't carried out later.
- The call gets a new tab, and Meet's other tabs close, because the agent can be in one call only.
- The room asks the program which call is wanted, at `/api/call`, and says how far it is: opening the call, asking to be let in, or in the call. The pages read the same address.
- The same address says which call a meeting is on in. About 5 seconds after that meeting has ended, so the agent can finish what it's saying, its tab leaves the call for Meet's first page. Nothing is pressed in Meet, and the call goes on for everybody else. It stays if it's called into the call again in those seconds, or if the program can't be reached for a while, and a call that somebody joined by hand, before any meeting began, is left alone.
- When somebody presses **Cancel** while it's still asking, it goes back to Meet's first page.
- If Google changes Meet's page, `meet-helper/addon/meet.js` is the only file to change. It has everything the add-on knows about the page.

| What the page says | What to do |
|---|---|
| The meeting room isn't running | Start it with `uv run buildberry room start` in the folder `agent` |
| The agent's browser doesn't answer | Stop the room and start it again |
| The browser isn't signed in to Google | Open it from the page and sign in there |
| The host said no | Ask them to let the agent in, and try again |
| Nobody let it in | Try again, and press **Admit** in the call |
| Meet doesn't know this call | Copy the link again |
| It can't find the button to join | Open the browser from the page and join by hand |

## The raised hand

When the agent's hand goes up on the board in a Google Meet meeting, its hand goes up in the call too, and it comes down when the board's hand does. The same add-on presses Meet's own button for that.

There's nothing to install. `room start` packs the add-on into the room, and Chrome has it from the start. If the room is already running, stop it and start it again between two meetings to bring in a changed add-on.

- It presses only when the hand on the board changes or the call has just appeared, and only if Meet's hand isn't right already. In between, people can press the button in the private view, and it stays as they leave it.
- When the program has been away for 5 seconds, the hand comes down.
- `buildberry ready` has a line **Raised hand in Google Meet**, and the program sends the same to the pages with its other services. It says if the button can't be found, or if a press changes nothing. The hand on the board works either way.

```
board's hand ─► program at 127.0.0.1:8790 ─► room/hand.py ─► add-on ─► Meet's button
```

## Pictures of a shared screen

When somebody shares a screen in the call and a job, an idea or a decision comes of what's said, the card gets a picture of the screen from the moment the words were said. The same add-on takes the pictures.

- It looks every 2 seconds and takes a picture only when the screen has clearly changed: WebP, or JPEG, at most 1600 pixels wide. While it stays the same, it says so every 10 seconds, and once when the sharing ends.
- Only the shared screen's video is ever drawn, so no face, name or chat is in a picture. If it isn't sure which video that is, it takes none. `meet-helper/addon/screen.js` is everything it knows about how Meet shows a shared screen, and it knows only English.
- `room/hand.py` posts the pictures to the program's `/api/screens`, with the room's password, while a Google Meet meeting is on. The program keeps the last 3 minutes in memory and saves only the pictures that cards need, under `screens/` in the data folder. Deleting a meeting's voices deletes them too. `agent/src/buildberry/screens/` has the rest, and `agent/settings/screens.toml` its settings.
- A picture that fails never disturbs the call: it's one line in Chrome's log, and the hand works as before.

```
shared screen ─► add-on ─► room/hand.py ─► program at 127.0.0.1:8790 ─► the card on the board
```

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
- The add-on runs only on `https://meet.google.com`, and looks only for the buttons, for what Meet says while it keeps somebody out, and for the shared screen. It makes no connection of its own: it talks to `room/hand.py`, which Chrome starts, and which connects only to the program. No other add-on or page may talk to that file. `addon.sh` packs the add-on with a key that's made for that one build and deleted in the same step.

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

`meet-helper/` has the add-on's own tests, which `scripts/check meet-helper` runs, and `test_hand.py` tests `room/hand.py`. `meet-helper/tests/screen.html` is a call with three people and one shared screen, where only the screen may be taken. `test_meet_hand.py` runs all of it in the room's Chrome, where `meet.google.com` leads to a page on this computer that has the same buttons:

```
BUILDBERRY_CALL=1 uv run pytest -s tests/live/test_meet_hand.py
```
