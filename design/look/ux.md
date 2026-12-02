# How BuildBerry works on screen

People, journeys, layout and motion. The pages beside this file show it: open `index.html`.

## Who uses it, and when

| Person | Where they are | What they need |
|---|---|---|
| **Host**, running the meeting | At the laptop, talking most of the time | One glance to see it's working. One tap to settle something, without reading |
| **Teammate** in the meeting | Across the table, or in Meet | To see that what they said was understood, and to object if it wasn't |
| **Returning teammate**, a week later | Alone, with a question or a pull request comment | "Why did we do this?" answered in ten seconds, then the voice as proof |
| **Audience** at the back | 8–10 m from a projector, never touches it | To follow along: what was just decided, and what the agent is doing |

The host is busy and the audience is far away. So the board shows one large thing at a time, and everything else keeps still.

## Journeys

**1. Start a meeting.** Open the site: the setup is already there, filled in from last time → check the place (*At the table*, *Google Meet*, *A recording*) and the names → the ready check has run by itself, and only speaks up about problems → read the consent sentence aloud → press *Everyone agreed, start*. One screen and one button. Google Meet adds one step: *Open the agent's Chrome*, where a person clicks Join.

**2. Final, or just an idea?** The talk reaches something that sounds settled → it's already written large on the board → under it, the question and three answers: *Final*, *Just an idea*, *Not a decision* → one tap, or saying the agent's name and "that's final" → the same place on the board now says Final, with *Undo* beside it. If nobody answers and the talk moves on, the question waits on that item and blocks nothing.

**3. Call on a raised hand.** The talk goes against a decision → in the next pause the hand goes up, with one short sound at the table → the board puts what was just said and the earlier decision together → *Call on* it, with the button or by name → it says one sentence, with *Stop* on screen → *Hear it* plays the old clip. *Not now* puts the hand down. After 60 seconds it goes down by itself.

**4. Find a decision and hear it.** *Decisions* opens on its map: a column for each meeting, with what replaced, depends on and conflicts with what → press a decision, and its choice, reason and play button appear beside the map → or type a word, or switch to the list → *Open the decision* for the whole story. On a phone it opens as the list.

**5. From a pull request to its decision.** BuildBerry Review's comment says what conflicts and links to the decision → the page opens on the choice and the reason, with no front page or sign-in between → play the clip, or go to the meeting it came from.

## Screens

| | Start and meetings | Live board | Decisions | One decision |
|---|---|---|---|---|
| **One job** | Get a meeting going | Show what was just settled | Find one | Explain one, and prove it |
| **Eye lands 1st** | The start button and the place | The newest item, or the question or hand on it | What replaced what, and what conflicts | The choice, as a sentence |
| **2nd** | Anything the ready check found | What the agent is doing | The selected decision: choice, reason, play | Why |
| **3rd** | Past meetings, newest first | The record of this meeting so far | Search, and the list | The voice clip and its exact words |
| **Left out** | Charts, totals, welcome text | The full transcript, menus, avatars, money | Filters beyond status, card previews | Scores, tags, comments |
| **Empty** | No meetings: the setup, plus *Play the sample meeting* | "Listening. Decisions will appear here." Places are numbered and blank | "Nothing is final yet", and a link to start a meeting | Never empty. A missing owner reads "No owner yet" and can be set there |
| **Waiting** | Ready check lines say "Checking…" and settle one by one | The agent says *Thinking*. Nothing else spins | The old list stays until the new one is ready | The text is there at once, and the clip loads after it |
| **Error** | The failing line turns into what to do: "Allow the microphone in Chrome's address bar". Start stays off only when the meeting couldn't work | See below | "Can't reach BuildBerry. Trying again." | No clip: the reason takes the player's place ("Voices from this meeting were deleted on 9 Dec") |

**The board's own states.** The agent's state has one fixed spot and is always a word: *Listening, Thinking, Speaking, Hand up, Muted, Paused, Reconnecting, Catching up, Meeting over*.

- **Reconnecting:** the record stays readable. A line says "Sound is kept for 60 seconds". The question goes quiet, and its answers and Ask switch off until the agent has caught up.
- **A longer gap** is named when the meeting ends: "2 minutes not heard, from 14:31".
- **A service is down:** one plain line by the state, such as "Can't speak right now. Answers are written here."
- **Meeting over:** the large area counts what's final, what's still an idea and what's open. An unanswered question stays under it, in the strong block.

## Getting around

Two links at the top of every page: **Meetings** (the first page) and **Decisions**. An item on the board opens its decision. A decision links to its meeting at the right minute. The board hides both links while a meeting runs, so the projector shows only the meeting, and *End meeting* brings them back.

Controls on the live board: **Ask** (hold to talk, or type), **Mute** (the agent keeps listening, but won't speak), **Pause** (it stops listening), **End meeting**. *Stop* sits under its words while it speaks, and Ask steps aside. Pressing an item opens edit, owner, link and withdraw in its own place. *Undo* appears beside whatever just changed.

## The board's layout

Cards arrive for 45 minutes, can't move by themselves, and must be readable from the back. A talk like the sample gives about one item every four minutes, so 12 on one screen is a full meeting, and a busy one needs about 20.

```
A. Timeline                B. Columns by topic         C. Map with a focus area
+------------------------+ +-----+-----+-----+-----+   +------------------------+
| 14:24 newest           | |Login|Front| API |Build|   |   o--o      +-------+  |
| 14:21 API docs         | | [ ] | [ ] | [ ] | [ ] |   |  /    \     | focus |  |
| 14:19 REST             | | [ ] |     | [ ] |     |   | o   o--o----|       |  |
| 14:15 ...              | | [ ] |     | [ ] |     |   |  \          +-------+  |
+------------------------+ +-----+-----+-----+-----+   +------------------------+

D. Now, and places [picked]
+-------------------------------+---------------+
| Agent: Listening              | 1 Sessions  F |   Left: one thing, rewritten
|                               | 2 Vite   idea |   where it stands
| NOW: one thing, very large    | 3 REST      F |
|                               | 4 ·           |   Right: every item takes the
| [ the question about it ]     | 5 ·           |   next free place and keeps it
+-------------------------------+---------------+
```

| | Cards stay put | Read from the back | After 45 minutes |
|---|---|---|---|
| **A** | No. Each arrival pushes the rest down | Only the top line | Early decisions are off the screen |
| **B** | Yes, until a topic needs a new column | No. Text shrinks with each column | Uneven columns, and topics guessed early turn out wrong |
| **C** | Only if the view never pans, and then the new card is tiny | Only the focus | Lines cross. It suits a person exploring later, so Decisions can use it |
| **D** | Yes. Only Now changes, and it changes in place | Now from 10 m, the record from 5 m | 12 places fit. The 13th starts a second page, the one time the view turns |

**D is the pick.** It separates the two needs the other layouts mix up. The audience needs the newest thing large, and the team needs the older things where they left them. It also needs no *Tidy up* button, because nothing gets untidy.

**What Now shows,** one at a time, first match wins: a raised hand, the agent's answer while it speaks, a waiting question, the newest item. Below it is the last line of talk, as heard, with Hindi in English letters.

**When the hand goes up,** the earlier decision lights up in the place it has had all along, so people find it where they remember it.

**On a phone,** Now comes first, the record is one column below it, and Ask stays at the thumb.

## Colour

The page is quiet. One block of strong colour appears when something needs an answer, and leaves when it's answered. **Wine red** is the agent asking, and the tag on what's settled. **Yellow** is what waits on a person: the main answer, a raised hand, a conflict. Nothing else is coloured in.

## Motion

One thing becomes another, so nobody has to work out what changed. It slows down into place and never bounces. `motion.js` holds all of it, and works on any markup with the same class names.

| Name | Curve | Length | For |
|---|---|---|---|
| **carry** | `cubic-bezier(.32, .72, 0, 1)` | 520 ms (320 to 560) | A thing going to its new place |
| **arrive** | `cubic-bezier(.2, .8, .2, 1)` | 280 ms, 12 px up, 20 to 45 ms apart | Something new |
| **leave** | `cubic-bezier(.4, 0, 1, 1)` | 140 ms, fade only | Something gone |
| **press** | `cubic-bezier(.2, .8, .2, 1)` | 120 ms, to 97% | A button under the finger |

| Moment | What moves, and why |
|---|---|
| **Heard** | Words that were said leave the line of talk and become the title. The other words rise between them. The question follows at 420 ms, so the title is read first |
| **Final** | The block of colour shrinks into the *Final* tag while the title lands in its numbered place. The question is gone because it was answered |
| **Hand up** | The agent's bars become a hand. The old decision lights up in the record, then its colour and words come across to the front, so you see where it came from |
| **Speaking** | Its words are all there at 45% and fill in as it says them. The agent's bars move quickly until it's done |
| **Voice clip** | The bar moves with the sound, and each word fills in when it's said |
| **Map** | Decisions come in by meeting, oldest first. Then the lines: depends on, replaced by, conflict. Under 1.1 s in all. Selecting another moves the one highlight |
| **Opening a decision** | Its title travels word by word from the record, or the map, to the top of its page. The side column stays and changes its contents |
| **Starting** | The consent block becomes the agent's mark |

**Rules**
- Only `transform`, `opacity`, the map's short line strokes and the colour of the decision you pick there are animated. No layout, blur or shadows.
- Text can be read at once, and a button works while it's still arriving. A new move makes the old one jump to its end.
- Items in the record never change places.
- Only the agent's mark repeats. Its three bars rise and fall slowly while it listens and quickly while it speaks, and turn into three dots that lift in turn while it thinks. Muted, paused, reconnecting and over are still.
- If two things happen together, the one that needs an answer moves, and the other is just there.
- With *reduce motion* on, everything is a 150 ms fade, and the bars stay still.

## The front page, for whoever builds it

It tells one story as you scroll, with one board pinned in the middle that changes while short lines of text pass beside it. Scrolling drives it both ways, and stopping halfway always shows a readable picture. Nothing takes over the scroll, and on a phone or with *reduce motion* the scenes are stacked as still pictures.

1. **Talk.** A line of real talk comes up word by word, with nothing else on the screen.
2. **A decision.** Those words become the title (*Heard*), and the question arrives.
3. **Settled.** *Final* is pressed, and the block becomes the tag in the record. More items fill their places.
4. **Raised hand.** Weeks of meetings go by in the record. New talk goes against number 1, the hand goes up, and the old decision comes forward with its voice.
5. **Pull request.** The same decision moves beside a code change, where BuildBerry Review's warning quotes it and links to it.
6. **Start a meeting.** The board shrinks back into the start button.
