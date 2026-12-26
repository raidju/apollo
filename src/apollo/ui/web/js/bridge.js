// =====================================================================
// bridge.js: the page's only way to talk to Python.
//
//   const songs = await Bridge.call("list_songs");
//
// Inside the Apollo window, calls go to api.py through pywebview.
// Opened in a normal browser, it uses fake songs and a fake tuner
// instead, so anyone can work on the look without Python or a mic.
// =====================================================================

const Bridge = (() => {
  // Apollo's window serves the page over http, so there it waits for Python
  // however long that takes. Opened as a file in a browser, it uses fake data.
  // It must never guess: a slow start would show fake songs in the real app.
  const openedAsFile = location.protocol === "file:";
  const ready = new Promise((resolve) => {
    if (openedAsFile) return resolve("fake");
    if (window.pywebview && window.pywebview.api) return resolve("python");
    window.addEventListener("pywebviewready", () => resolve("python"));
  });

  async function call(name, ...args) {
    const mode = await ready;
    if (mode === "python") return window.pywebview.api[name](...args);
    if (!(name in Fake)) return { planned: "not in the fake data yet" };
    return Fake[name](...args);
  }

  // ---------------- Fake data for browser work ----------------
  const started = Date.now();
  const STEP_NAMES = ["File", "Split", "Notes", "Tab"];
  const LABELS = ["Importing", "Separating guitar", "Finding notes", "Writing tab"];

  // scores: the best score of each part, null for a part that was not played yet
  function fakeSong(id, title, hue, scores, doneSteps = 4) {
    const steps = STEP_NAMES.map((name, i) => ({
      name, state: i < doneSteps ? "done" : i === doneSteps ? "running" : "pending",
    }));
    const percent = Math.round((100 * doneSteps) / 4);
    const ready = doneSteps >= 4;
    const parts = !ready ? [] : scores.map((score, i) => ({
      part_id: i + 1, name: `Part ${i + 1}`, start_s: i * 25, end_s: i * 25 + 24,
      best_hit_pct: score, best_speed_pct: score && 75,
    }));
    const played = scores.filter((score) => score !== null);
    const next = parts.find((p) => (p.best_hit_pct || 0) < 80);
    return {
      id, title, hue, percent, steps, parts, error: null, in_hand: true,
      status: ready ? "ready" : "prepping",
      status_text: ready ? "Ready · 0 lessons" : `Prepping · ${percent}% · ${LABELS[doneSteps]}`,
      score_pct: played.length ? played.reduce((a, b) => a + b) / played.length : null,
      next_up: next ? { ...next, speed_pct: next.best_hit_pct ? 75 : 100 } : null,
    };
  }

  function failedSong(id, title, hue) {
    const song = fakeSong(id, title, hue, [], 1);
    song.steps[1].state = "failed";
    return { ...song, status: "failed", status_text: "Split step failed · Retry", error: "This is what a failed song looks like." };
  }

  function fakeSongs() {
    // Add #no-songs to the address to see the menu before the first song
    if (location.hash === "#no-songs") return [];
    // One song finishes a step every 4 seconds, so the prepping look can be checked
    const prepped = Math.min(4, 1 + Math.floor((Date.now() - started) / 4000));
    const none = [null, null, null];
    return [
      fakeSong("a1", "Blackbird", 10, [96, 91, 78, 64, 40, null]),
      fakeSong("b2", "Riff demo", 250, [88, 72]),
      fakeSong("c3", "Wonderwall", 130, [93, 90, 85, 81, 55, 70]),
      fakeSong("d4", "Bass line", 190, [61, null, null, null]),
      fakeSong("e5", "Voice memo", 70, none, prepped),
      fakeSong("f6", "Garage take", 310, [74, 52, 38]),
      fakeSong("g7", "Slow blues in A, second try with the new strings", 200, [70, 66]),
      fakeSong("h8", "Porch jam", 80, [82, null, null, null, null, null, null, null, null, null]),
      failedSong("i9", "Try this one", 320),
      fakeSong("j10", "Kitchen riff", 20, [77, 69, 58, 44]),
      fakeSong("k11", "Night drive", 260, none),
    ];
  }

  const fakeSettings = { launch: "rows", launch_turns: false, launches: ["rows", "slice", "roll", "letters", "echo", "wave"] };

  // Three earned, one of them new, and two that are part of the way
  const fakeAchievements = [
    ["First take", "Play any part of a song to the end.", "letters", "Letters drop", 1, 1],
    ["Clean part", "Play one whole part clean, at any speed.", "line", "Line", 0, 1],
    ["Three songs", "Practice three different songs.", "echo", "Echo", 3, 3],
    ["Every part", "Get every part of one song clean.", "stretch", "Stretch", 4, 6],
    ["Five days", "Practice on 5 different days.", "wave", "Wave", 5, 5],
    ["Two hours", "Practice for two hours in all.", "zoom", "Fly through", 75, 120],
  ].map(([name, how, launch, launch_name, have, need]) => ({
    id: name.toLowerCase().replaceAll(" ", "_"), name, how, launch, launch_name, have, need,
    earned_at: have === need ? "2026-12-26T16:05:00-07:00" : null,
    is_new: name === "Five days",
  }));

  const Fake = {
    home() {
      const songs = fakeSongs();
      const parts = songs.filter((s) => s.next_up).slice(0, 3).map((s) => ({ song_id: s.id, ...s.next_up }));
      return {
        songs,
        tonight: { parts, minutes: 6 * parts.length },
        continue: songs.length ? { song_id: songs[0].id, ...songs[0].next_up } : null,
      };
    },
    list_songs() {
      return fakeSongs().map(({ parts, score_pct, next_up, ...short }) => short);
    },
    song_status(id) { return Fake.list_songs().find((s) => s.id === id); },
    import_song() { return { planned: "In the real app this opens the file picker" }; },
    retry_prep() { return { planned: "In the real app this preps the song again" }; },
    list_achievements() {
      const open = ["Rows", "Slice", "Roll"].map((name) => ({
        id: name.toLowerCase(), name, unlocked: true, unlocked_by: null,
      }));
      const earned = fakeAchievements.map((a) => ({
        id: a.launch, name: a.launch_name, unlocked: a.earned_at !== null, unlocked_by: a.name,
      }));
      return { achievements: fakeAchievements, launches: [...open, ...earned] };
    },
    achievements_seen() { fakeAchievements.forEach((a) => { a.is_new = false; }); return null; },
    get_settings() { return { ...fakeSettings }; },
    save_settings(changes) { return { ...Object.assign(fakeSettings, changes) }; },
    tuner_start() { return { error: null }; },
    tuner_stop() { return null; },
    tuner_reading() {
      // A string that drifts in and out of tune around A2
      const t = (Date.now() - started) / 1000;
      const cents = Math.round(18 * Math.sin(t * 0.7));
      return { note: "A2", cents, string: 1, in_tune: Math.abs(cents) <= 5 };
    },
  };

  return { call, ready };
})();
