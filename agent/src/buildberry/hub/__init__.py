"""The heart of the program: it keeps meetings and decisions, and serves the pages.

- `state.py`: one meeting as it is now
- `store.py`: everything on disk
- `engine.py`: the only part that changes a meeting. It takes what pages ask for and what other parts publish
- `server.py`: the web addresses, the site, and who may open them
- `sample.py`: plays the sample meeting

**How another part works with it.** A part publishes what it has, and the hub saves it and shows it on every page:

| Publish | What the hub does |
|---|---|
| `Heard`, `Speakers`, `SoundLost`, `AgentChanged`, `AnswerGiven` | Shows it. A name that a person gave a voice stays |
| `FinalQuestionAsked`, `HandUp`, `HandDown` | Shows it, and closes it when a person reacts |
| `ConflictQuestionAsked` | The same. It also puts down a hand that's up for one of the older decisions |
| `StepsProposed` | Makes all of the steps or none. One on a locked card becomes a suggestion |
| `RecordWritten` | Saves it, then publishes `RecordSaved` |
| `ClipCut` | Notes it in the record, then publishes `RecordSaved`. `RecordWritten` never changes a clip |
| `ForgetTalk` | Deletes what was said in old meetings. Their boards and decisions stay |
| `ScreenShown` | Shows it. `screens/` keeps the pictures, so the meeting doesn't change |
| `SoundHealth`, `ServiceHealth`, `Money` | Puts them together into `Health`, every second |
| Any request of a page, such as `EndMeeting`, with a new request ID | The same as if a page had asked |

It publishes `MeetingStarted`, `MeetingEnded`, `StepMade`, `SuggestionMade`, `FinalQuestionAnswered`,
`ConflictQuestionAnswered`, `HandDown` and `RecordSaved`, and every request of a page that it agreed to, before anything
that comes of it. So the voice acts on `Mute` and the sound on `PauseListening`. What names something that doesn't exist
is refused and logged.

The answer to a conflict question is several steps that belong together. Undoing one of them undoes them all and asks
the question again, which the hub then publishes as `ConflictQuestionAsked`. Undoing that brings the answer back.

When the program starts again in the middle of a meeting, `MeetingStarted` comes again. A part has to subscribe before
it waits for anything else, or it misses that one.

Any part may open a `Store` to read what was saved before it started. Only the engine writes.
"""
