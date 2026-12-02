# How BuildBerry works on screen

This page covers people, journeys and layout. Colour and type are in the three directions beside it.

## Who uses it, and when

| Person | Where they are | What they need |
|---|---|---|
| **Host**, running the meeting | At the laptop, talking most of the time | One glance to see it's working. One tap to settle something, without reading |
| **Teammate** in the meeting | Across the table, or in Meet | To see that what they said was understood, and to object if it wasn't |
| **Returning teammate**, a week later | Alone, with a question or a pull request comment | "Why did we do this?" answered in ten seconds, then the voice as proof |
| **Audience** at the back | 8–10 m from a projector, never touches it | To follow along: what was just decided, and what Mulberry is doing |

The host is busy and the audience is far away. So the board shows one large thing at a time, and everything else keeps still.

## Journeys

**1. Start a meeting.** Open the site: the setup is already there, filled in from last time → check the place (*At the table*, *Google Meet*, *A recording*) and the names → the ready check has run by itself, and only speaks up about problems → read the consent sentence aloud → press *Everyone agreed, start*. One screen and one button. Google Meet adds one step: *Open Mulberry's Chrome*, where a person clicks Join.

**2. Final, or just an idea?** The talk reaches something that sounds settled → it's already written large on the board → under it, the question and three answers: *Final*, *Just an idea*, *Not a decision* → one tap, or "Mulberry, that's final" → the same place on the board now says Final, with *Undo* beside it. If nobody answers and the talk moves on, the question waits on that item and blocks nothing.

**3. Call on a raised hand.** The talk goes against a decision → in the next pause the hand goes up, with one short sound at the table → the board puts what was just said and the earlier decision together → *Call on Mulberry* (or "Yes, Mulberry?") → it says one sentence, with *Stop* on screen → *Hear it* plays the old clip. *Not now* puts the hand down. After 60 seconds it goes down by itself.

**4. Find a decision and hear it.** *Decisions* → type a word, or look through the list by area → open it → the choice and the reason are at the top → press play.

**5. From a pull request to its decision.** Cranberry's comment says what conflicts and links to the decision → the page opens on the choice and the reason, with no front page or sign-in between → play the clip, or go to the meeting it came from.

## Screens

| | Start and meetings | Live board | Decisions | One decision |
|---|---|---|---|---|
| **One job** | Get a meeting going | Show what was just settled | Find one | Explain one, and prove it |
| **Eye lands 1st** | The start button and the place | The newest item, or the question or hand on it | The search box | The choice, as a sentence |
| **2nd** | Anything the ready check found | What Mulberry is doing | Names of decisions, grouped by area | Why |
| **3rd** | Past meetings, newest first | The record of this meeting so far | What replaced or conflicts with what | The voice clip and its exact words |
| **Left out** | Charts, totals, welcome text | The full transcript, menus, avatars, money | Filters beyond status, card previews | Scores, tags, comments |
| **Empty** | No meetings: the setup, plus *Play the sample meeting* | "Listening. Decisions will appear here." Places are numbered and blank | "Nothing is final yet", and a link to start a meeting | Never empty. A missing owner reads "No owner yet" and can be set there |
| **Waiting** | Ready check lines say "Checking…" and settle one by one | Mulberry says *Thinking*. Nothing else spins | The old list stays until the new one is ready | The text is there at once, and the clip loads after it |
| **Error** | The failing line turns into what to do: "Allow the microphone in Chrome's address bar". Start stays off only when the meeting couldn't work | See below | "Can't reach BuildBerry. Trying again." | No clip: the reason takes the player's place ("Voices from this meeting were deleted on 9 Dec") |

**The board's own states.** Mulberry's state has one fixed spot and is always a word: *Listening, Thinking, Speaking, Hand up, Muted, Paused, Reconnecting, Catching up, Meeting over*.

- **Reconnecting:** the record stays readable. A line says "Sound is kept for 60 seconds". Final and Ask switch off until it's back.
- **A longer gap** is written into the record at its minute: "2 minutes not heard".
- **A service is down:** one plain line by the state, such as "Can't speak right now. Answers are written here."
- **Meeting over:** the large area sums up what's final, what's still an idea, and what's open. Unanswered questions come first.

## Getting around

Two links at the top of every page: **Meetings** (the first page) and **Decisions**. An item on the board opens its decision. A decision links to its meeting at the right minute. The board hides both links while a meeting runs, so the projector shows only the meeting, and *End meeting* brings them back.

Controls on the live board: **Ask** (hold to talk, or type), **Mute** (Mulberry keeps listening, but won't speak), **Pause** (it stops listening), **End meeting**. *Stop* replaces Ask while it speaks. Pressing an item opens edit, owner, link and withdraw in its own place. *Undo* appears beside whatever just changed.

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
+-----------------------------------------------+
| NOW: one thing, very large        Mulberry:   |   Rewritten where it stands
| and the question or hand about it  Listening  |
+-----------------------------------------------+
| 1 Sessions in Postgres   Final  |  7  ·       |   Every item takes the next
| 2 Move to Vite           Idea   |  8  ·       |   free place and keeps it
| 3 REST                   Final  |  9  ·       |
+-----------------------------------------------+
```

| | Cards stay put | Read from the back | After 45 minutes |
|---|---|---|---|
| **A** | No. Each arrival pushes the rest down | Only the top line | Early decisions are off the screen |
| **B** | Yes, until a topic needs a new column | No. Text shrinks with each column | Uneven columns, and topics guessed early turn out wrong |
| **C** | Only if the view never pans, and then the new card is tiny | Only the focus | Lines cross. It suits a person exploring later, so Decisions can use it |
| **D** | Yes. Only Now changes, and it changes in place | Now from 10 m, the record from 5 m | 12 places fit. The 13th starts a second page, the one time the view turns |

**D is the pick.** It separates the two needs the other layouts mix up. The audience needs the newest thing large, and the team needs the older things where they left them. It also needs no *Tidy up* button, because nothing gets untidy.

**What Now shows,** one at a time, first match wins: a raised hand, Mulberry's answer while it speaks, a waiting question, the newest item. Below it is the last line of talk, exactly as heard.

**When the hand goes up,** the earlier decision lights up in the place it has had all along, so people find it where they remember it.

**Each direction arranges the places its own way:** as rows on a sign, as a facing page, or by the minute things were said. The rules above hold in all three.

**On a phone,** Now comes first, the record is one column below it, and Ask stays at the thumb.
