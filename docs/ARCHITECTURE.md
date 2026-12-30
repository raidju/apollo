# Architecture

How the app is split into modules, what each step does, and exactly what one module hands to the next. How a module works inside is up to its owner and goes in that module's spec.

## How it works

```mermaid
flowchart TD
  subgraph PREP["Prep: once per song, a few minutes, in the background"]
    P1["P1 Import song"] --> P2["P2 Pull audio<br/>ffmpeg"] --> P3["P3 Split instruments<br/>Demucs"] --> P4["P4 Find notes<br/>Basic Pitch"] --> P5["P5 Build chart"]
  end
  subgraph LIVE["Live: every practice run, milliseconds per step"]
    L1["L1 Calibrate once"] --> L2["L2 Play and listen<br/>sounddevice"] --> L3["L3 Detect pitch"] --> L4["L4 Find note starts"] --> L5["L5 Score"] --> L6["L6 Show results"]
  end
  subgraph TUNER["Tuner: anytime, no song needed"]
    T1["T1 Listen"] --> T2["T2 Detect pitch"] --> T3["T3 Show tuning"]
  end
  P3 -- "backing track" --> L2
  P5 -- "chart" --> L2
  P5 -- "chart" --> L5
```

Open a step to see what it does. These describe the idea, not the code.

<details>
<summary><b>P1 · Import a song</b> · module <code>ingest</code></summary>

The user picks an audio or video file they already own. The app gives it an ID based on the file itself, so importing the same file twice doesn't redo the work. If the file type isn't supported or the file can't be read as audio, the import stops with a message. It doesn't check for silence or limit the length yet.

**Hands off:** a new song in the library, waiting to be prepped.
</details>

<details>
<summary><b>P2 · Pull out the audio</b> · module <code>ingest</code> · ffmpeg</summary>

Every format (MP3, MP4 video, WAV) becomes the same kind of audio file, so later steps only understand one format.

**Hands off:** `mix.wav`, the full song.
</details>

<details>
<summary><b>P3 · Split the instruments</b> · module <code>separate</code> · Demucs</summary>

A trained model pulls each instrument into its own track. Every track except the user's instrument is mixed back together to make the backing track. This is the slowest step, a few minutes per song, and it's what the progress bar tracks.

**Hands off:** the isolated instrument to P4, and the backing track to L2.
</details>

<details>
<summary><b>P4 · Find the notes</b> · module <code>transcribe</code> · Basic Pitch</summary>

A second trained model lists every note it hears in the isolated instrument, with start and end times. That list includes mistakes, so the notes nobody played are taken out: by `note_filter`, which learned from recordings of real guitarists, or by the simple rules in `clean` for synths, other instruments, and low-tuned guitars. When the guitar is tuned low, the model listens a second time with the audio an octave higher, because it hears very low strings badly.

**Hands off:** a cleaned note list.
</details>

<details>
<summary><b>P5 · Build the chart</b> · module <code>chart</code> · Apollo's code</summary>

Drops anything the instrument can't physically play, and groups notes into chords. For guitar it picks a string and fret for every note (`fingering`). It looks at the whole song at once, so the hand moves little and never has to reach a chord wider than five frets.

**Hands off:** the chart, used for the scrolling display and for scoring.
</details>

<details>
<summary><b>L1 · Calibrate once</b> · modules <code>guitar_input</code>, <code>timing_check</code> · Apollo's code</summary>

The user strums, sees which input's bar jumps, and picks it. Then they play along with 8 clicks. Every laptop, mic, and headphone combination adds a slightly different delay, so the app measures this one and saves it. Run again only when the setup changes.

**Hands off:** the chosen input, and one saved delay value for this setup.
</details>

<details>
<summary><b>L2 · Play and listen</b> · module <code>audio_io</code> · sounddevice</summary>

Plays the backing track and records the user at the same time, through one audio connection so both share a clock. Each recorded chunk is stamped with the moment in the song the user was hearing. The chart scrolls along with the music.

**Hands off:** recorded chunks, each with its song time.
</details>

<details>
<summary><b>L3 · Detect pitch</b> · module <code>pitch</code> · Apollo's code</summary>

Many times a second, works out which note is sounding, how confident that guess is, and how loud it is. Uses a known method called YIN, written by the team.

**Hands off:** a stream of pitch readings. The tuner uses the same ones.
</details>

<details>
<summary><b>L4 · Find note starts</b> · modules <code>onsets</code>, <code>strums</code> · Apollo's code</summary>

`onsets` turns the stream of readings into notes actually played. A held note counts once, two quick repeats count twice, and each note is timed from when it started.

A second listener, `strums`, works from the sound itself instead of the pitch readings. It waits for a pluck, then picks out up to six notes ringing together. That is how strummed chords, and notes played while other strings ring, get heard.

**Hands off:** one event per note heard.
</details>

<details>
<summary><b>L5 · Score it</b> · module <code>scoring</code> · Apollo's code</summary>

Matches each played note to the nearest chart note and grades it: right note and on time scores well, wrong note or nothing played gets marked. Extra notes don't cost points.

**Hands off:** a grade per note, updated live.
</details>

<details>
<summary><b>L6 · Show results</b> · module <code>ui</code></summary>

Shows the share of notes hit, the share hit perfectly, how early or late the user tended to be, and which notes they missed, so they know which section to loop next.
</details>

<details>
<summary><b>T1 to T3 · Tuner</b> · modules <code>audio_io</code>, <code>pitch</code>, <code>tuner</code></summary>

Listens without playing anything, runs the same pitch detector tuned for a steady reading over a fast one, and shows the nearest note, how many cents sharp or flat it is, and which string it probably is.
</details>

## Modules

The owner looks after a module and can explain how it works. The reviewer checks changes to it, and is never the owner. **Team: put a real name in place of every _name_.**

| Module | Job | Owner | Reviewer |
| --- | --- | --- | --- |
| store | The only module that knows the folder layout; reads, writes, and checks every file below | _name_ | _name_ |
| ingest | P1 and P2 | _name_ | _name_ |
| separate | P3 | _name_ | _name_ |
| lead_track | Picks which separated track the chart is made from, for P3 and P4 | _name_ | _name_ |
| held_notes | Joins a held note that was heard in pieces, for P4 | _name_ | _name_ |
| note_filter | Decides which notes heard on a guitar were really played, for P4 | _name_ | _name_ |
| clean | Removes false notes with simple rules, for P4 | _name_ | _name_ |
| fingering | Picks a string and fret for every note, for P5 | _name_ | _name_ |
| transcribe | P4 | _name_ | _name_ |
| chart | P5 | _name_ | _name_ |
| tuning | Works out the guitar tuning for P5 | _name_ | _name_ |
| jobs | Runs the prep steps in a background process with progress and cancel | _name_ | _name_ |
| audio_io | L2 and T1 | _name_ | _name_ |
| pitch | L3 and T2 | _name_ | _name_ |
| onsets | L4 | _name_ | _name_ |
| strums | L4 for several strings at once: finds the notes in a strum | _name_ | _name_ |
| scoring | L5 | _name_ | _name_ |
| tuner | T3 | _name_ | _name_ |
| live_tuner | Runs T1 to T3 with the real mic, for the ui | _name_ | _name_ |
| playalong | Connects L2 to L5: frames → pitch → note starts → score. Same code for a recording file and the live mic | _name_ | _name_ |
| chords | Finds the strums in a chart and makes their chords easier: root notes or power chords. Plain Python | _name_ | _name_ |
| parts | Splits a song into parts, renaming, the player's own parts. Plain Python, no audio | _name_ | _name_ |
| practice | Choosing a section, song time to clip time, saved lessons. Plain Python, no audio | _name_ | _name_ |
| history | Remembers how every practice run went, and works out best scores, the last run, and accuracy by day. Plain Python | _name_ | _name_ |
| achievements | What the player has done in practice, and which launch each one opens. Worked out from the history. Plain Python | _name_ | _name_ |
| plan | Changing the lesson plan: add, remove and move a part. Plain Python | _name_ | _name_ |
| trouble | Finds the few seconds of a run that went worst, ready to loop. Plain Python | _name_ | _name_ |
| stretch | Slows the backing track with the pitch kept, and cuts practice clips from it | _name_ | _name_ |
| live_practice | Runs L2 to L5 for one live run and gives the ui the song time and score | _name_ | _name_ |
| recorded_guitar | Loads a recorded guitar to use in place of the mic, and lines it up with the song | _name_ | _name_ |
| hands_free | Decides when hands-free practice plays, waits, goes back, or slows down. Plain Python, no audio | _name_ | _name_ |
| live_hands_free | Runs a hands-free session: plays the backing track when `hands_free` says so, and listens the whole time | _name_ | _name_ |
| takes | The list of recorded practice runs: which are kept, starred, or deleted. Plain Python | _name_ | _name_ |
| take_recorder | Saves the player's own sound during a run, and which moment of the song goes with it | _name_ | _name_ |
| listen_back | Mixes a recorded run with the song, for three ways to listen, and measures how loud each layer is for the bars | _name_ | _name_ |
| session | One practice session for the ui: starts each loop, saves its score and recording, and offers a faster speed | _name_ | _name_ |
| take_player | Plays a recorded run for the Listen back screen | _name_ | _name_ |
| overview | Works out what the Songs and Song screens show from the saved files: part names, best scores, what's next, where to continue. Plain Python | _name_ | _name_ |
| library | The short summary of a song that the home menu shows. Plain Python | _name_ | _name_ |
| guitar_input | L1: lists the inputs, shows how loud each one is, and finds the chosen one again by name | _name_ | _name_ |
| timing_check | L1: plays 8 clicks and measures how late the player's notes arrive | _name_ | _name_ |
| settings | Saved device settings | _name_ | _name_ |
| letting_go | Closes a mic or speakers without waiting forever, for when one was unplugged | _name_ | _name_ |
| paths | Where songs and settings are kept, from source or as a packaged app | _name_ | _name_ |
| ui | Every screen | _name_ | _name_ |
| dev_gui | The old preview window, until the new one can do everything | _name_ | _name_ |
| \_\_main\_\_ | The commands: `python -m apollo` and everything after it | _name_ | _name_ |
| benchmark | Measures how well notes are found and playing is scored. Not used by the app itself | _name_ | _name_ |

The ui never imports Demucs, torch, or Basic Pitch. Only the background prep process does. Keeping the heavy models out of the main app keeps memory use steady during long sessions.

## Rules for every handoff

- **Time** is seconds from the start of the song, as a float. No beats, frames, or milliseconds cross a module boundary.
- **Pitch** is a MIDI note number: A above middle C is 69, low E on a guitar is 40.
- **Guitar strings** are numbered 0 = lowest string.
- **Every JSON file** has `"schema_version": 1`. A breaking change bumps it.
- **Write files atomically:** write to a temp file, then rename, so a crash never leaves half a file.

## Handoffs

These shapes are fixed. Change one only through a PR that updates this file and tags the owner on the other side.

### Song folder (`store`)

```
songs/achievements.json  what the player has earned, over all songs
songs/plan.json          the lesson plan, once the player has changed it
songs/<song_id>/
  song.json              title, length, which prep steps are done
  prep_progress.json     how far prep is, only while it runs
  mix.wav                full song, 44.1 kHz stereo
  stems/<stem>.wav       one track per instrument, same length as mix.wav
  backing/<target>.wav   every stem except the one the chart was made from
  notes/<target>.json    notes from P4
  chart/<target>.json    chart from P5
  parts/<target>.json    the parts of the song and their names
  lessons.json           saved lessons
  history.json           how every practice run went
  takes.json             the list of recorded practice runs
  takes/<take_id>.wav    the player's sound from one run, without the song
  slowed/<target>_<speed>.wav   backing track at the last slow speed used
  clip/<target>.wav      the section being practiced right now
```

A guitar chart is normally made from the `guitar` stem. When a song has no guitar, `lead_track` picks the stem that holds the lead (usually `other`), and the chart, notes, and backing files are still named `guitar`, because that is what the user plays.

`song_id` is the first 16 hex characters of the SHA-256 of the imported file. `songs/` is gitignored.

### song.json (`jobs` → `ui`)

```json
{
  "schema_version": 1,
  "song_id": "3f9a1c0e7b2d4a61",
  "title": "user-editable",
  "duration_s": 212.48,
  "stages": {"ingest": "done", "separate": "done", "transcribe": {"guitar": "done"}, "chart": {"guitar": "running"}},
  "error": null
}
```

Stage values are `pending`, `running`, `done`, or `failed`. Only `jobs` writes `stages` and `error`.

`prep_progress.json` has `percent` of the whole wait, `step_pct` of the current step, and `left_s`, the seconds left, or `null` until it can be measured. Prep saves it every second. When it hasn't changed for 15 seconds, nobody is preparing the song.

### Notes (`transcribe` → `chart`)

```json
{
  "schema_version": 1,
  "target": "guitar",
  "events": [{"start_s": 12.304, "end_s": 12.771, "midi": 64, "amplitude": 0.62}]
}
```

Sorted by `start_s`. Values from Basic Pitch are numpy types and have to be converted to plain Python numbers before saving.

### Chart (`chart` → `ui`, `scoring`)

```json
{
  "schema_version": 1,
  "instrument": "guitar",
  "tuning": [40, 45, 50, 55, 59, 64],
  "capo": 0,
  "notes": [{"id": 0, "start_s": 12.304, "end_s": 12.771, "midi": 64, "string": 4, "fret": 5, "chord": null}]
}
```

The chart module guarantees, and the tests check:

1. Notes are sorted by `start_s`.
2. Every note has `end_s` after `start_s`.
3. For guitar, `tuning[string] + capo + fret == midi`.
4. No two notes overlap on the same string.
5. Notes the instrument can't play are dropped, never moved up or down an octave, unless the player chose `low_note_mode: "shift"`.

Notes that belong to one chord share a `chord` number and the same `start_s`.

### Practice history (`history` → `ui`)

```json
{
  "schema_version": 1,
  "runs": [{
    "run_id": 1, "target": "guitar", "start_s": 12.304, "end_s": 18.92,
    "speed_pct": 70, "chord_mode": "as_played", "played_at": "2026-12-23T16:05:00-07:00",
    "finished": true, "waited": false, "after_restart": false, "notes_graded": 24, "hit_pct": 87.5, "perfect_pct": 62.5,
    "usual_timing_error_ms": 14.2, "extra_notes": 3, "missed_at_s": [13.1, 15.72, 18.02]
  }]
}
```

One run is one time through a section, so a loop played five times is five runs. Save it with `store.add_run(song_id, history.make_run(...))` after checking `history.is_worth_saving(score)`. All times are song time at every speed. `chord_mode` comes from the chart, or `as_played` if the chart doesn't have one. A run that stopped early has `finished` false: it counts for accuracy by day, but never as a best score. The same goes for `waited`, a run where practice stopped or went back for the player. A section with runs but no best score has been practiced, just not played straight through yet. A best score can come from a slowed run, so show its speed next to it. `after_restart` is true when the player gave up on a try just before this run, after at least half of its notes. That try isn't saved, but it starts the count of clean runs again.

After saving a run, `history.faster_speed_offer(data, notes)` gives the speed to offer the player, or `None`. `notes` are the chart notes that were played. It's only an offer: nothing changes until the player says yes, and then the next run is made at that speed. It never competes with hands-free practice, which only slows down and returns to the speed the player chose: a run it had to slow down is saved as `waited`, so it doesn't count.

`history.is_struggling(data, notes)` is true after two rough runs in a row at the same speed. `trouble.find_trouble_spot(notes, section, runs)` gives the few seconds of a section that went worst the last time they were played, or `None`. It needs 3 notes missed in a row, or 6 strums, because Apollo sometimes misses a note that was played right.

A song's score on its poster only counts runs of a part or of the whole song. A few seconds the player picked to loop are left out until they are saved as a part, so practicing a hard bit never pulls the score down.

### Achievements (`achievements` → `ui`)

```json
{
  "schema_version": 1,
  "earned": {"first_take": {"earned_at": "2026-12-26T16:05:00-07:00", "seen": true}}
}
```

Everything is worked out from the saved runs, and nothing is counted during practice. Only what was earned is saved, so an achievement is never lost, even when its song is deleted. `earned_at` is the time of the run that did it. `seen` is false until the player has been told.

A run is clean by the same rule as for the faster speed offer: finished, not `waited`, and 85% of the notes hit, or down to 70% for chords. The section also needs at least 8 notes.

Each achievement opens one launch, the animation that plays when a song opens. `rows`, `slice`, and `roll` are open from the start. The list is `ACHIEVEMENTS` in `achievements.py`. To add one, write a function that gives back the dates that count, and add a line to the list. Never change an `id`, because it is saved. Its launch also needs a drawing in `ui/web/js/launches-earned.js` and its name in `settings.LAUNCHES`. `save_settings` refuses a launch that is still locked, and `launches` in the settings lists only the unlocked ones.

### Recorded runs (`takes` → `listen_back`, `ui`)

```json
{
  "schema_version": 1,
  "takes": [{
    "take_id": 1, "target": "guitar", "start_s": 12.304, "end_s": 18.92,
    "speed_pct": 70, "chord_mode": "as_played", "played_at": "2026-12-24T10:00:00-07:00",
    "finished": true, "waited": false, "hit_pct": 87.5, "duration_s": 13.2, "starred": false,
    "pieces": [{"at_s": 0.12, "length_s": 13.08, "song_s": 10.904, "speed_pct": 70}]
  }]
}
```

Each song keeps its 5 newest recordings, plus every starred one. Only the player's sound is saved, mono and 16-bit, about 5 MB a minute. A piece says that `at_s` seconds into the recording, the song was at `song_s`, and it went on for `length_s` at that speed. A normal run has one piece. A hands-free run has one for each time the song played, and the waiting in between isn't saved. `song_s` can be a little below 0, before the song begins.

To record a run, pass `record_to=store.new_take_path(song_id)` to `LivePractice` or `LiveHandsFree`, but only if `settings.record_practice` is on. It is off until the player says yes to the question before their first practice. After it ends, call `store.save_take(song_id, takes.make_take(run, recorder.pieces, recorder.duration_s))`, where `run` is from `history.make_run`, or `recorder.discard()`. Do this before starting the next run, which writes over the same file.

`listen_back.mix_take(store, song_id, take_id, way_to_listen)` gives the sound to play. The ways are `full_song` (original guitar included), `just_me`, and `band` (original guitar taken out). All three have the same length, so the ui can switch between them at any moment.

### Practice clip (`stretch` → `audio_io`, `scoring`, `ui`)

```
PracticeClip: audio_path, chart, clock
```

One section of a song at one speed: a 2 second lead-in, the section, then a half second tail. `chart` has the same shape as above, but holds only the section's notes, and their times count from the start of the clip instead of the song. That way playback and scoring treat a clip like any other song, and the timing windows mean the same thing at every speed. Note ids don't change. `chart` also says which chord setting it was made with, in `chord_mode`. `clock.to_song_time()` turns clip time back into song time for the scrolling tab. To loop, play the same clip again.

### Parts (`parts` → `ui`)

```json
{
  "schema_version": 1,
  "parts": [{
    "part_id": 1, "name": "Part 1", "start_s": 0.52, "end_s": 24.7, "made_by_player": false
  }]
}
```

`store.load_parts()` makes the parts from the chart the first time and saves them. After that they never move, even if the chart changes, because practice scores are matched to a part by its times. When a part is practiced, `practice.fit_section()` moves its edges by up to 30 ms to fit notes that moved when the song was prepped again. Save the run with the part's own times. To rename a part or add one, pass the result of `parts.save_part()` to `store.write_parts()`. The parts are in song order, and one the player made can overlap the others. Times are song time. A long rest between two parts belongs to neither.

### Lessons (`practice` → `ui`)

```json
{
  "schema_version": 1,
  "lessons": [{
    "lesson_id": 1, "name": "Intro riff", "target": "guitar",
    "start_s": 12.304, "end_s": 18.92, "speed_pct": 70, "chord_mode": "power", "created_at": "2026-12-22T16:00:00"
  }]
}
```

Section times are song time. Speeds are 50, 60, 70, 75, 80, 90, or 100 percent. `chord_mode` is `as_played`, `roots`, or `power`.

### Lesson plan (`plan` → `ui`)

```json
{
  "schema_version": 1,
  "parts": [{ "song_id": "3f2a9c", "start_s": 0.52, "end_s": 24.7 }]
}
```

One file for all songs, `plan.json` in the songs folder. Without the file, Apollo picks a plan from what is next in each song. The player's first change saves what was on the screen, and from then on the plan is theirs until they press Let Apollo pick. A part whose song was removed or isn't ready is left out when the plan is shown.

### Played note (`onsets` and `strums` → `scoring`)

```
PlayedEvent: song_time_s (when the note started), midi (int), confidence (0 to 1),
             maybe (other notes that could be in the same pluck, often empty)
```

A strum arrives as several of these with the same time, one per note heard. `onsets` and `strums` can both report the same pluck; scoring counts it once.

Scoring ignores `maybe`. Only `strums` fills it in, and only `hands_free` uses it, so a strum that was probably right doesn't send the player back.

A MIDI keyboard could produce these directly later, and scoring wouldn't need to change.

### Grades (`scoring` → `ui`)

```
NoteResult:   note_id, grade, timing_error_ms (negative = early), played_midi
SessionScore: hit_pct, perfect_pct, mean_abs_timing_ms, extra_notes, results
```

Grades are `perfect`, `good`, `early`, `late`, `wrong_pitch`, or `miss`. Starting timing windows are 50 ms for perfect, 100 ms for good, and 150 ms to count at all. They get tuned by playtesting.

### What the page can call (`ui/api.py`)

Each one is `await pywebview.api.NAME(...)` in the page. Times are song time. If something goes wrong that the player can fix, the answer is only `{"error": "what to tell them"}`.

| Call | Gives back |
| --- | --- |
| `home()` | `songs` (each summary plus `score_pct`, `last_played_at`, `next_up`, and `parts` with best scores), `tonight` (`parts`: the next part of up to three songs, the ones played last first, or the parts the player picked; `minutes`; and `made_by_player`), `worth_adding` (up to two weak parts that aren't in the plan), `continue`, `last_recording`, and `accuracy_by_day` for all songs |
| `list_songs()`, `song_status(song_id)` | The summary: `id`, `title`, `hue`, `status` (`prepping`, `ready` or `failed`), `status_text`, `steps`, `error`, and while it is prepared `percent`, `step_pct`, `left_s`, and `in_hand` (false if nobody is working on it) |
| `pick_songs()` | The paths of the files the player chose, or an empty list |
| `import_path(path)`, `retry_prep(song_id)` | The song's summary. Prep starts in the background |
| `add_sample_song()` | The sample song's summary. It is ready at once |
| `plan_add(song_id, start_s, end_s)`, `plan_remove(…)`, `plan_move(…, by)`, `plan_reset()` | The same as `home()`. `by` is -1 for earlier or 1 for later. Reset goes back to Apollo's pick |
| `remove_song(song_id)` | Nothing. Deletes the song with its tab, scores and recordings |
| `song(song_id)` | The same summary, plus `parts` with best scores, `lessons`, `takes` (newest first), and `accuracy_by_day` for this song |
| `get_chart(song_id, chord_mode)` | `chart`, and `retune`: how to tune the guitar, empty for standard tuning |
| `snap_section(song_id, from_s, to_s)` | `start_s` and `end_s` of a rough drag, moved so no note is cut |
| `save_part(song_id, name, start_s, end_s)`, `delete_part(song_id, part_id)` | The updated song. Saving a part that has these times already renames it |
| `save_lesson(song_id, name, start_s, end_s, speed_pct, chord_mode)`, `delete_lesson(song_id, lesson_id)` | The updated song |
| `practice_open(song_id, options)` | The first `practice_status()`. Options, all of which can be left out: `start_s` and `end_s`, `speed_pct`, `chord_mode`, `hands_free`, `loop`, and `stretch` (a `start_s` and `end_s` inside the section to loop right away, with the section to go back to) |
| `practice_loop(from_s, to_s)` | The status of a new practice of just that stretch, at the same speed, with the same chords. The times can be a rough drag over the tab. Without times, it goes back to the section practice was opened with |
| `practice_status()` | How practice is going, below |
| `practice_do(action, speed_pct)` | The new status. Actions: `play`, `pause`, `restart`, `go_back`, `hear` (the real guitar from the current piece on, and again to stop), `slower`, `faster`, `set_speed`, `finish` |
| `practice_results()` | The best run of the last practice: `run` (as in the history, with `take_id`), `grades`, and `best_before_pct`. `null` if nothing was played |
| `star_take(song_id, take_id, starred)`, `delete_take(song_id, take_id)` | The updated song |
| `delete_every_take()` | `deleted`: how many recordings there were, in all songs |
| `listen_bars(song_id, take_id)` | `band`, `song_guitar` and `player`: how loud each one is along the recording, from 0 to 1, to draw as bars |
| `listen_open(song_id, take_id, way_to_listen)`, `listen_status()` | `state` (`loading`, `playing`, `paused`, `finished`, or `stopped`), `time_s`, `duration_s`, `way_to_listen`, `volume`, `error` |
| `listen_do(action, value)`, `listen_close()` | Actions: `play`, `pause`, `seek` (to a second), `listen_to` (another way, from the same moment), `volume` (of the player, 0 to 100) |
| `inputs_open()`, `inputs_levels()` | `inputs`: every input with its `name`, `level` (0 to 1), `channel` (the plug the guitar seems to be in, from 1), `is_default`, and `works` (false if it could not be turned on) |
| `inputs_pick(name)`, `inputs_close()` | Pick saves the input and gives back the settings. Both stop listening |
| `timing_start()`, `timing_status()` | `finished`, `clicks` (how many have sounded), `late_ms` (for each click, how late the note was, or `null`), `gap_ms` (between two clicks), `latency_ms` (the result, already saved), `problem` (why there is no result), and `error` |
| `timing_stop()` | Nothing. If the check wasn't over, the timing stays as it was |
| `list_achievements()` | `achievements` and `launches`. An achievement has `name`, `how` (to earn it), `launch` and `launch_name`, `have` and `need` (3 of 5 days), `earned_at` or `null`, and `is_new`. A launch has `id`, `name`, `unlocked`, and `unlocked_by`, the name of its achievement |
| `achievements_seen()` | Nothing. Call it once the new ones have been shown, on the results and never during practice |
| `get_settings()`, `save_settings(changes)` | The settings, plus the speeds, chord settings and unlocked launches to pick from, and `songs_folder` |

`continue` and `next_up` can be passed to `practice_open` as the options, as they are. `next_up` is the first part with a best score under 80%. Show `best_speed_pct` and `best_chord_mode` next to a best score, because it can come from an easier run.

The practice status:

- `state`: `loading`, `waiting`, `playing`, `hearing`, `paused`, or `finished`. `reason` says why it waits, as in a hands-free session below. `loading` also shows for a moment between two loops
- `song_time_s`, `speed_pct`, `getting_ready`, `pieces`, `piece`, `next_note_ids`, `stops`, and `go_backs`, as in a hands-free session
- `no_input`: this computer has no guitar or mic, so the song plays and nothing is graded
- `grades` (note id to grade) and `hit_pct` for this time through
- `runs`: every finished time through, as saved in the history, plus the `take_id` of its recording
- `faster_speed_pct`: the speed to offer after the last run, or `null`. To say yes, call `set_speed` and then `restart`, so the new speed starts with a fresh try
- `slower_speed_pct`: the speed for the one-time message that offers to slow down, or `null`. It comes after two rough loops in a row, once ever, and stays until the next loop ends. Show the message and let it turn into the Slow down button. Yes works the same way as for the faster speed. To see it again while building the screen, call `save_settings({"slow_down_offered": false})`
- `trouble_spot`: `start_s` and `end_s` of the few seconds that went worst, or `null`. Pass them to `practice_loop`. It is still there after practice ends, for the results
- `recording`: whether this run is being recorded. The screen shows a sign while it is
- `came_from`: the longer section this stretch was picked from, or `null`. While it is there, show a way back, which calls `practice_loop()`
- `suggested_latency_ms`: the latency setting that would put the last run's timing in the middle. Only suggest it if the player felt on time
- `error` (practice has ended), `save_problem` (practice goes on, but a run was not saved), and `hear_problem` (the real guitar can't be played)

Restart throws the current try away. Finishing early saves what was played. A run that was paused, went back, or changed speed is saved as `waited`, so it never counts as a best score.

### Owner decides

Decided so far:

- **Audio frames** (`audio_io` → `pitch`): `(song_time_s, frame)`, where `frame` is 2048 mono float32 samples and `song_time_s` is the time of its first sample. A new frame every 512 samples (about 12 ms).
- **Pitch readings** (`pitch` → `onsets`): `(song_time_s, PitchReading)` pairs, in time order. See docs/specs/pitch.md.
- **Live run** (`live_practice` → `ui`): the ui makes a `LivePractice(chart, backing_path, latency_ms)`, calls `start()` (returns None or an error message), polls `status()`, and calls `stop()`. The status is `song_time_s`, `duration_s`, `finished`, `error`, and `score` (a SessionScore of the notes that have gone by). `song_time_s` moves in small steps, so the ui glides between polls.
- **Hands-free session** (`live_hands_free` → `ui`): the ui makes a `LiveHandsFree(chart, section, load_track, speed_pct, latency_ms, settings)`, calls `start()`, polls `status()`, and calls `stop()`. For the keys there are `play()`, `pause()`, `restart()`, `go_back()`, `set_speed()`, and `hear()`, which needs `load_guided` (see `guided.py`). `still_slowed` is a slow-down to give the next loop as `slowed`. The status holds:
  - `state`: `waiting`, `playing`, `hearing`, `paused`, or `finished`, and `reason` for not playing: `first_note`, `stopped`, `missed`, `slowed`, or `by_hand`
  - `song_time_s`, `speed_pct`, and `getting_ready` (a new speed is still being made)
  - `pieces`: the section cut into pieces of about 2 to 4 seconds, each with `start_s`, `end_s`, `hit_pct`, and `state` (`new`, `clean`, or `missed`). `piece` is the current one, and `next_note_ids` are the notes that start it. Charts have no bars, so pieces are what the song goes back by
  - `stops`, `go_backs`, `score` (the latest try at every note), `first_try_hit_pct`, `finished`, and `error`
- **Recorded guitar** (`recorded_guitar` → `live_practice`, `live_hands_free`): mono float32 samples at the backing track's rate, starting when the track does. `load_in_step` makes it from any audio file. The status of both kinds of run says `from_recording`, so a screen can show that the guitar isn't live.
- **Settings file** (`settings`): `{"schema_version": 1, "latency_ms": 0.0, "guitar_input": "", "guitar_channel": 1, "guitar_asked": false, "record_practice": false, "recording_asked": false, "hands_free": false, "start_on_first_note": true, "wait_when_stopped": true, "go_back_on_misses": true, "slow_down": true, "slow_down_offered": false, "launch": "rows", "launch_turns": false, "skip_launch": false, "still_background": false, "letter_keys": true}`. The caller says where it lives. `latency_ms` is extra delay on top of what the audio driver reports, from -500 to 500. `guitar_input` is the name of the input, empty for the computer's default, and `guitar_channel` is the plug on it, from 1. `guitar_asked` is whether the guitar setup has been shown, which happens once before the first practice. `record_practice` is whether runs are recorded, and only counts once `recording_asked` is true: the player was asked and answered. `hands_free` is whether practice waits for the player by itself, and the four after it are what it does: start on the first note, wait, go back, and slow down. `slow_down_offered` is whether practice has made its one offer to slow down. `launch` is the animation when a song starts: `rows`, `slice` or `roll`. `launch_turns` is whether a different one plays each time, and `skip_launch` turns them all off. `still_background` stops the moving words. `letter_keys` is whether T, R, S, H and L work as shortcuts. If the file is damaged, recording is off.

- **Screens** (`ui/web/`): every screen opens through `places.js`. `Places.show()` slides a panel in next to the song list, and `Places.launch()` gives the whole window to practice. Build the contents with `dom.js`, so everything that can be clicked is a real button with a name. After a redraw, `Dom.redraw()` keeps the keyboard where it was. `fake.js` has pretend answers for every call, for working in a browser.

Still open:

These cross a boundary too, but their owner defines them in their spec: the tuner display data, and the progress messages from `jobs`.

## Known limits to design around

- **Ghost notes:** Basic Pitch adds a quieter extra note above real notes (an overtone). The chart module has to filter them out.
- **Very fast notes:** Basic Pitch skips notes shorter than about an eighth of a second by default. The setting can be lowered.
- **Chords:** `strums` hears most of the notes in a strum, not all of them. In v1, hearing any one note of a chord on time counts.
- **Piano:** Demucs's piano track has a lot of bleed from other instruments. Guitar is the recommended first instrument.
- **Speakers:** a mic near the speakers hears the backing track. Use a cable, headphones, or both at the demo.

## Build order

1. Every module starts as a stub that returns fake data in the shapes above, so the whole app runs end to end in week one.
2. Swap in real modules one PR at a time. The app must still run after every merge.
3. `tests/fixtures/` holds one example of every handoff file. Each module tests against them.
