# Decisions

One line per decision: date — decision — why.

- 2026-09 — GitHub Flow, one required reviewer per PR — the review doubles as practice for explaining code to judges
- 2026-09 — uv, Python 3.12, committed uv.lock — same install on Windows and Mac
- 2026-09 — tested setup script instead of Docker — lower risk across six machines
- 2026-10 — architecture and handoff formats fixed in docs/ARCHITECTURE.md — modules can be built separately
- 2026-11-09 — the name is Apollo everywhere — one name in code, docs, and the presentation
- 2026-12-20 — the new GUI uses pywebview — screens are HTML and CSS, so they can look the way we want while the rest of the app stays in Python
- 2026-12-22 — python-stretch (Signalsmith Stretch) slows songs down, rendered ahead instead of live — keeps the pitch, has ready-made Windows and Mac installs, and its MIT license is simpler than the GPL alternatives
- 2026-12-22 — songs below low E get a chart in a low tuning; moving the notes up an octave is a setting the player can choose — pitches match the song by default, and nobody is forced to retune
- 2026-12-23 — after hands-free practice slows down for a hard part, one clean pass brings the player's speed back the next time it waits — otherwise one hard part leaves the rest of the song slow
- 2026-12-23 — each song keeps its 5 newest practice recordings, plus any the player stars — a good run is never lost by forgetting to press Record, and looping can't fill the disk
- 2026-12-24 — Apollo offers to slow down once ever, and after that the player presses the Slow down button — asking again and again would get in the way
- 2026-12-25 — achievements open extra launch animations, and never practice features; Rows, Slice and Roll are open to everyone — nobody has to earn something they need to practice
- 2026-12-26 — recording is off until the player says yes, and a sign shows while it records — a mic can also pick up other people in the room
- 2026-12-26 — if the chosen guitar input is unplugged, Apollo says so instead of using another mic — a laptop mic would hear the song and give wrong scores without anyone knowing why
- 2026-12-26 — the lesson plan is Apollo's pick until the player changes it, and then theirs until they give it back — nothing they put together disappears overnight
- 2026-12-26 — closing Apollo stops song preparation, and the next start continues it — it used to keep running unseen, and opening Apollo again could prepare the same song twice
- 2026-12-26 — the sample song is our own tune, made by our own code — anyone can try Apollo right away, and nobody else owns any of it
