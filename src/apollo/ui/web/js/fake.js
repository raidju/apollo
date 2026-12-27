// =====================================================================
// fake.js: pretend answers for every call in api.py, so the screens can be
// worked on in a normal browser. Never used inside the Apollo window.
//
// Add one of these to the address of index.html:
//   #no-songs    before the first song
//   #hands-free  practice that waits for the player
//   #ask         recording was never asked about
//   #new-guitar  the guitar was never set up
//   #no-input    nothing is plugged in
// =====================================================================

const Fake = (() => {
  const started = Date.now();
  const daysAgo = (n) => new Date(Date.now() - n * 86400000).toISOString();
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
      best_hit_pct: score, best_speed_pct: score && (score > 90 ? 100 : 75), best_chord_mode: score && "as_played",
      speed_pct: score > 90 || score === null ? 100 : 75, chord_mode: "as_played",
    }));
    const played = scores.filter((score) => score !== null);
    const next = parts.find((p) => (p.best_hit_pct || 0) < 80) || null;
    return {
      id, title, hue, percent, steps, parts, error: null, in_hand: true, step_pct: ready ? 0 : 40, left_s: ready ? null : 25 * (4 - doneSteps),
      status: ready ? "ready" : "prepping",
      status_text: ready ? "Ready" : `Prepping · ${percent}% · ${LABELS[doneSteps]}`,
      score_pct: played.length ? played.reduce((a, b) => a + b) / played.length : null,
      next_up: next,
      last_played_at: played.length ? daysAgo(0) : null,
    };
  }

  function failedSong(id, title, hue) {
    const song = fakeSong(id, title, hue, [], 1);
    song.steps[1].state = "failed";
    return { ...song, status: "failed", status_text: "Split step failed · Retry", error: "Your computer ran out of memory while Apollo was separating the guitar. Close a few other programs, then try again." };
  }

  const removed = new Set();
  let hasSample = false;

  function fakeSongs() {
    return everySong().filter((song) => !removed.has(song.id));
  }

  function everySong() {
    // Add #no-songs to the address to see the menu before the first song
    const sample = fakeSong("sample", "Sample song", 37, [null, null, null, null]);
    if (location.hash === "#no-songs") return hasSample ? [sample] : [];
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

  const isNewGuitar = ["#new-guitar", "#no-songs", "#no-input"].includes(location.hash);
  const fakeSettings = {
    launch: "rows", launch_turns: false, launches: ["rows", "slice", "roll", "letters", "echo", "wave"],
    skip_launch: false, songs_on_side: false, still_background: false, letter_keys: true, latency_ms: 40,
    guitar_input: isNewGuitar ? "" : "Guitar interface", guitar_channel: 1, guitar_asked: !isNewGuitar,
    recording_asked: location.hash !== "#ask", record_practice: location.hash !== "#ask", slow_down_offered: false,
    hands_free: location.hash === "#hands-free", start_on_first_note: true, wait_when_stopped: true, go_back_on_misses: true, slow_down: true,
    songs_folder: "C:\\Users\\you\\Apollo\\songs",
  };

  // Three earned, one of them new, and two that are part of the way
  const fakeAchievements = [
    ["First take", "Play any part of a song to the end.", "letters", "Letters drop", 1, 1],
    ["Clean part", "Play one whole part clean, at any speed.", "line", "Line", 0, 1],
    ["Three songs", "Practice 3 different songs.", "echo", "Echo", 3, 3],
    ["Every part", "Get every part of one song clean.", "stretch", "Stretch", 4, 6],
    ["Five days", "Practice on 5 different days.", "wave", "Wave", 5, 5],
    ["Two hours", "Practice for 2 hours in total.", "zoom", "Fly through", 75, 120],
  ].map(([name, how, launch, launch_name, have, need]) => ({
    id: name.toLowerCase().replaceAll(" ", "_"), name, how, launch, launch_name, have, need,
    earned_at: have === need ? "2026-12-26T16:05:00-07:00" : null,
    is_new: name === "Five days",
  }));


  // ---------------- The lesson plan ----------------
  let playersPlan = null;      // null while Apollo picks

  function planParts() {
    const songs = fakeSongs();
    if (playersPlan) return playersPlan.filter((p) => !removed.has(p.song_id));
    return songs.filter((s) => s.next_up).slice(0, 3).map((s) => ({ song_id: s.id, ...s.next_up }));
  }

  const isPart = (id, start) => (p) => p.song_id === id && p.start_s === start;

  function changePlan(change) {
    playersPlan = change([...planParts()]);
    return Fake.home();
  }

  // ---------------- Recordings ----------------
  let takes = [[64, 0, 4, true], [78, 0, 3, false], [58, 1, 4, false], [91, 2, 2, true], [96, 9, 1, false]].map(([pct, days, part, starred], i) => ({
    take_id: 5 - i, name: `Part ${part}`, start_s: (part - 1) * 25, end_s: part * 25 - 1, hit_pct: pct, played_at: daysAgo(days),
    starred, speed_pct: 75, chord_mode: "as_played",
  }));
  let listening = null;        // { way, at, from, playing, volume }
  const TAKE_S = 24;

  function listenStatus() {
    if (!listening) return null;
    const time = Math.min(TAKE_S, listening.from + (listening.playing ? (Date.now() - listening.at) / 1000 : 0));
    return { state: time >= TAKE_S ? "finished" : listening.playing ? "playing" : "paused", time_s: time, duration_s: TAKE_S, way_to_listen: listening.way, volume: listening.volume, error: null };
  }

  // ---------------- Practice ----------------
  // A player who hits most notes. The second loop goes badly, so the slow down offer shows.

  function fakeChart() {
    const notes = [];
    for (let i = 0; i < 400; i++) {
      const string = [4, 2, 1, 3, 5, 2, 0, 3][(i * 7 + (i >> 2)) % 8];
      notes.push({ id: `n${i}`, start_s: 0.5 + i * 0.42, end_s: 0.8 + i * 0.42, string, fret: (i * 5 + string) % 4 + (i % 11 === 0 ? 9 : 0) });
    }
    return { notes, tuning: [40, 45, 50, 55, 59, 64], chord_mode: "as_played" };
  }

  const PIECE_S = 3;
  const SPEEDS = [50, 60, 70, 75, 80, 90, 100];
  let practice = null;

  function openPractice(options, cameFrom = null) {
    const start_s = options.start_s ?? 0;
    const end_s = options.end_s ?? 160;
    practice = {
      start_s, end_s, speed: options.speed_pct || 100, chord_mode: options.chord_mode || "as_played", came_from: cameFrom, runs: [], grades: {}, at: Date.now(),
      song_time_s: start_s - 1, state: "waiting", reason: fakeSettings.hands_free ? "first_note" : null, readyAt: Date.now() + (fakeSettings.hands_free ? 2500 : 900),
    };
    return practiceStatus();
  }

  function practiceStatus() {
    if (!practice) return null;
    const p = practice;
    const now = Date.now();
    const passed = ((now - p.at) / 1000) * (p.speed / 100);
    p.at = now;
    if (p.state === "waiting" && now > p.readyAt) p.state = "playing";
    if (p.state === "playing" || p.state === "hearing") p.song_time_s += passed;
    if (p.state === "hearing" && p.song_time_s >= p.end_s) hearIt(p);
    const notes = fakeChart().notes.filter((n) => n.start_s >= p.start_s && n.start_s < p.end_s);
    const isBad = p.runs.length === 1;
    const isHard = (note) => note.start_s >= p.start_s + 3 && note.start_s < p.start_s + 9;
    for (const [i, note] of notes.entries()) {
      if (p.state !== "playing" || note.start_s + 0.2 > p.song_time_s || p.grades[note.id]) continue;
      p.grades[note.id] = (isBad && isHard(note) ? i % 5 !== 0 : i % 9 === 1) ? "miss" : i % 7 === 3 ? "late" : i % 13 === 5 ? "early" : "perfect";
    }
    if (p.state === "playing" && p.song_time_s >= p.end_s) endLoop(true);
    const pieces = [];
    for (let at = p.start_s; at < p.end_s; at += PIECE_S) {
      const mine = notes.filter((n) => n.start_s >= at && n.start_s < at + PIECE_S).map((n) => p.grades[n.id]);
      const done = mine.length && !mine.includes(undefined);
      pieces.push({ start_s: at, end_s: Math.min(p.end_s, at + PIECE_S), hit_pct: null, state: !done ? "new" : mine.includes("miss") ? "missed" : "clean" });
    }
    return {
      state: p.state, reason: p.reason, getting_ready: false, hands_free: fakeSettings.hands_free, start_s: p.start_s, end_s: p.end_s,
      song_time_s: p.song_time_s, speed_pct: p.speed, chord_mode: p.chord_mode, pieces, piece: Math.max(0, Math.min(pieces.length - 1, Math.floor((p.song_time_s - p.start_s) / PIECE_S))),
      next_note_ids: notes.filter((n) => n.start_s >= p.song_time_s).slice(0, 1).map((n) => n.id), grades: { ...p.grades }, runs: [...p.runs],
      faster_speed_pct: p.runs.length === 1 && p.speed < 100 ? p.speed + 5 : null, slower_speed_pct: p.runs.length === 2 ? SPEEDS.findLast((s) => s <= p.speed - 10) || null : null,
      trouble_spot: p.runs.length > 1 ? { start_s: p.start_s + 3, end_s: p.start_s + 9 } : null, recording: fakeSettings.record_practice && p.state === "playing",
      came_from: p.came_from, suggested_latency_ms: 55, error: null, save_problem: null, hear_problem: null,
    };
  }

  // Plays from the current piece, and comes back to it
  function hearIt(p) {
    if (p.state !== "hearing") return Object.assign(p, { state: "hearing", heard_from_s: p.song_time_s, song_time_s: p.song_time_s - 0.5 });
    return Object.assign(p, { state: "waiting", song_time_s: p.heard_from_s, readyAt: Date.now() + 900 });
  }

  function endLoop(finished) {
    const p = practice;
    const marks = Object.values(p.grades);
    if (!marks.length) return;
    const hit_pct = (100 * marks.filter((g) => g !== "miss").length) / marks.length;
    p.runs.push({ hit_pct, finished, waited: false, speed_pct: p.speed, chord_mode: p.chord_mode, start_s: p.start_s, end_s: p.end_s, usual_timing_error_ms: 38, take_id: fakeSettings.record_practice ? 5 : null });
    p.lastGrades = p.grades;
    Object.assign(p, { grades: {}, song_time_s: p.start_s - 1, state: "waiting", readyAt: Date.now() + 1500 });
  }

  // ---------------- Guitar setup ----------------
  // Someone strums the interface every 1.7 seconds. The first timing check goes well,
  // and the second one hears too little.
  const CLICK_MS = 800;
  let timing = null;           // when the clicks started
  let timingChecks = 0;

  function fakeInputs() {
    const sinceStrum = ((Date.now() - started) % 1700) / 1700;
    return [
      { name: "Guitar interface", is_default: false, level: 0.9 * (1 - sinceStrum) ** 2, channel: 1, works: true },
      { name: "Laptop microphone", is_default: true, level: 0.08 * Math.random(), channel: 1, works: true },
      { name: "Webcam microphone", is_default: false, level: 0, channel: 1, works: false },
    ];
  }

  function timingStatus() {
    if (timing === null) return null;
    const passed = Date.now() - timing - 1500;
    const clicks = Math.max(0, Math.min(8, Math.floor(passed / CLICK_MS) + 1));
    const isGood = timingChecks % 2 === 1;
    const finished = passed > 8 * CLICK_MS;
    const late = [null, 61, 38, 45, 42, 30, 47, 41];
    if (finished && isGood) fakeSettings.latency_ms = 42;
    return {
      finished, clicks, late_ms: late.map((ms, i) => (i < clicks && (isGood || i % 4 === 1) ? ms : null)), gap_ms: CLICK_MS,
      latency_ms: finished && isGood ? 42 : null, error: null,
      problem: finished && !isGood ? "Apollo heard a note on 2 of the 8 clicks. Turn your guitar up, or check that you picked the right input." : null,
    };
  }

  const Fake = {
    inputs_open() {
      if (location.hash === "#no-input") return { error: "Apollo can't find a guitar or a mic. Plug one in, then press Look again." };
      return Fake.inputs_levels();
    },
    inputs_levels() { return { inputs: fakeInputs() }; },
    inputs_pick(name) { return Fake.save_settings({ guitar_input: name, guitar_asked: true }); },
    inputs_close() { return null; },
    timing_start() {
      timing = Date.now();
      timingChecks++;
      return timingStatus();
    },
    timing_status() { return timingStatus(); },
    timing_stop() { timing = null; return null; },
    home() {
      const songs = fakeSongs();
      const parts = planParts();
      const isIn = (s, p) => parts.some(isPart(s.id, p.start_s));
      const worth = songs.flatMap((s) => s.parts.filter((p) => p.best_hit_pct !== null && !isIn(s, p)).map((p) => ({ song_id: s.id, ...p })));
      return {
        songs,
        tonight: { parts, minutes: 6 * parts.length, made_by_player: playersPlan !== null },
        worth_adding: worth.sort((x, y) => x.best_hit_pct - y.best_hit_pct).slice(0, 2),
        continue: songs.length ? { song_id: songs[0].id, ...songs[0].next_up } : null,
      };
    },
    list_songs() {
      return fakeSongs().map(({ parts, score_pct, next_up, ...short }) => short);
    },
    song_status(id) { return Fake.list_songs().find((s) => s.id === id); },
    pick_songs() { return { planned: "In the real app this opens the file picker" }; },
    add_sample_song() {
      hasSample = true;
      return Fake.song_status("sample");
    },
    remove_song(id) { removed.add(id); return null; },
    song(id) {
      const song = fakeSongs().find((s) => s.id === id);
      const days = [52, 58, 55, 63, 66, 64, 71, 74, 79].map((hit_pct, i) => ({ day: i, hit_pct }));
      return { ...song, takes: song.score_pct ? takes : [], accuracy_by_day: song.score_pct ? days : [], lessons: [] };
    },
    get_chart() { return { chart: fakeChart(), retune: "" }; },
    save_part(id, name) { App.toast(`In the real app this saves the name “${name}”`); return Fake.song(id); },
    plan_add(id, start) {
      const part = fakeSongs().find((s) => s.id === id).parts.find((p) => p.start_s === start);
      return changePlan((parts) => [...parts, { song_id: id, ...part }]);
    },
    plan_remove(id, start) { return changePlan((parts) => parts.filter((p) => !isPart(id, start)(p))); },
    plan_move(id, start, end, by) {
      return changePlan((parts) => {
        const at = parts.findIndex(isPart(id, start));
        parts.splice(at + by, 0, ...parts.splice(at, 1));
        return parts;
      });
    },
    plan_reset() { playersPlan = null; return Fake.home(); },
    practice_open(id, options) {
      const { start_s = 0, end_s = 160, stretch } = options;
      return openPractice({ ...options, ...stretch }, stretch ? { start_s, end_s } : null);
    },
    practice_loop(from, to) {
      const { start_s, end_s, came_from: first, speed } = practice;
      if (from === null) return openPractice({ ...first, speed_pct: speed });
      return openPractice({ start_s: from, end_s: to, speed_pct: speed }, first || { start_s, end_s });
    },
    practice_status() { return practiceStatus(); },
    practice_do(action, value) {
      const p = practice;
      practiceStatus();
      if (action === "hear") hearIt(p);
      else if (p.state === "hearing") hearIt(p);
      if (action === "play") p.state = "playing";
      if (action === "pause") p.state = "paused";
      if (action === "restart") Object.assign(p, { grades: {}, song_time_s: p.start_s - 1, state: "playing" });
      if (action === "go_back") p.song_time_s = Math.max(p.start_s - 1, p.song_time_s - 4);
      if (action === "slower") p.speed = Math.max(50, p.speed - 5);
      if (action === "faster") p.speed = Math.min(100, p.speed + 5);
      if (action === "set_speed") p.speed = value;
      if (action === "finish") {
        endLoop(false);
        p.state = "finished";
      }
      return practiceStatus();
    },
    practice_results() {
      if (!practice?.runs.length) return null;
      return { run: practice.runs.at(-1), grades: practice.lastGrades, best_before_pct: 78 };
    },
    star_take(id, takeId, starred) { takes = takes.map((t) => (t.take_id === takeId ? { ...t, starred } : t)); return Fake.song(id); },
    delete_take(id, takeId) { takes = takes.filter((t) => t.take_id !== takeId); return Fake.song(id); },
    delete_every_take() {
      const deleted = takes.length;
      takes = [];
      return { deleted };
    },
    listen_open(id, takeId, way) { listening = { way, at: Date.now(), from: 0, playing: true, volume: 100 }; return listenStatus(); },
    listen_status() { return listenStatus(); },
    listen_do(action, value) {
      if (!listening) return null;
      listening.from = action === "seek" ? value : listenStatus().time_s;
      listening.at = Date.now();
      if (action === "play" || action === "pause") listening.playing = action === "play";
      if (action === "listen_to") listening.way = value;
      if (action === "volume") listening.volume = value;
      return listenStatus();
    },
    listen_close() { listening = null; return null; },
    listen_bars() {
      const wave = (speed, floor) => Array.from({ length: 90 }, (_, i) => floor + (1 - floor) * Math.abs(Math.sin(i * speed) * Math.sin(i * 0.31)));
      return { band: wave(1.7, 0.3), song_guitar: wave(2.3, 0.15), player: wave(0.9, 0.1) };
    },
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

  return Fake;
})();
