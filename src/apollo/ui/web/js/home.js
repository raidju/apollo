// =====================================================================
// home.js: the home menu. Your songs down the left edge, the chosen song
// along the bottom, and tonight's plan on the right edge.
//
// Python works out every score, what is next and the plan (api.py, home()).
// This file only shows them. While a song is prepping it asks again every
// second, so the prep step stays up to date.
// =====================================================================

const Home = (() => {
  const $ = (id) => document.getElementById(id);
  const home = $("home");
  const list = $("songList");
  const bar = $("songBar");
  const tonight = $("tonight");
  const nav = $("nav");
  const { make, button, keyed, kbd, redraw } = Dom;
  const { colorOf, percent } = Words;

  const POLL_MS = 1000;
  const WHEEL_MS = 110;        // one song per notch, however fast the wheel spins
  const NAME_SIZE = 62;        // units (see edges.js): the song name's size, and how far
  const NAME_SIZE_MIN = 28;    // it may shrink so a long name still fits
  const NAME_WIDTH = 350;

  let songs = null;            // null until the first list arrives
  let plan = { parts: [], minutes: 0, made_by_player: false };
  let worthAdding = [];        // parts the plan could use, for the lesson plan screen
  let chosenId = null;
  let searching = "";
  let pollTimer = null;
  let wheelAt = 0;

  const isReady = (song) => song.status === "ready";
  const songById = (id) => songs.find((s) => s.id === id);
  const chosen = () => songs?.find((s) => s.id === chosenId);
  const shown = () => songs.filter((s) => s.title.toLowerCase().includes(searching));

  // ---------------- Getting the songs ----------------

  // Everything about every song. While songs prep, `pollStatus` keeps up with less work.
  async function refresh() {
    clearTimeout(pollTimer);
    let failed = false;
    try {
      take(await Bridge.call("home"));
    } catch {
      failed = true;           // keep what is on screen, and ask again
      if (songs === null) {
        songs = [];
        draw();
      }
    }
    if (songs.length === 0) drawFirstTime();   // the guitar may have been set up
    pollLater(failed ? refresh : pollStatus, failed);
  }

  // `latest` is what home() in api.py gives back
  function take(latest) {
    const isSame = JSON.stringify([latest.songs, latest.tonight, latest.worth_adding]) === JSON.stringify([songs, plan, worthAdding]);
    if (isSame) return;
    if (songs === null && latest.continue) chosenId = latest.continue.song_id;
    songs = latest.songs;
    plan = latest.tonight;
    worthAdding = latest.worth_adding;
    draw();
    PlanScreen.update();
  }

  async function pollStatus() {
    let latest;
    try {
      latest = await Bridge.call("list_songs");
    } catch {
      return pollLater(pollStatus, true);
    }
    const now = new Map(latest.map((s) => [s.id, s]));
    const same = now.size === songs.length && songs.every((s) => now.get(s.id)?.status === s.status);
    if (!same) {                           // a song was added or finished: get its parts too
      await refresh();
      return SongScreen.reload();
    }
    const updated = songs.map((s) => ({ ...s, ...now.get(s.id) }));
    if (JSON.stringify(updated) !== JSON.stringify(songs)) {
      const open = SongScreen.openId();
      const isOpenOne = open && JSON.stringify(songById(open)) !== JSON.stringify(updated.find((s) => s.id === open));
      songs = updated;
      draw();
      if (isOpenOne) SongScreen.reload();
    }
    pollLater(pollStatus);
  }

  function pollLater(ask, always = false) {
    const anyPrepping = songs.some((s) => s.status === "prepping");
    Background.setActivity({ prepping: anyPrepping });
    clearTimeout(pollTimer);
    if (anyPrepping || always) pollTimer = setTimeout(ask, POLL_MS);
  }

  // ---------------- Drawing ----------------

  function draw() {
    if (!chosen()) chosenId = songs.length ? songs[0].id : null;
    drawList();
    drawTonight();
    drawBar();
    drawFirstTime();
    home.dataset.drawn = "yes";            // the packaged app's self-check waits for this
  }

  function drawList() {
    const rows = shown().map((song) => {
      const marks = { ready: percent(song.score_pct).replace("%", ""), failed: "!" };
      const row = keyed(button("song-row", [make("span", "", song.title), make("b", "", marks[song.status] || "…")], () => pick(song.id)), `song ${song.id}`);
      row.dataset.id = song.id;
      row.style.setProperty("--c", colorOf(song));
      row.title = song.title;
      const words = { failed: "needs attention", prepping: "being prepared" }[song.status]
        || (song.score_pct === null ? "new" : `average best ${percent(song.score_pct)}`);
      Dom.named(row, `${song.title}, ${words}`);
      return row;
    });
    if (!rows.length) rows.push(make("p", "no-songs", songs.length ? "No matching songs" : "No songs yet"));
    redraw(list, () => rows);
    markChosen();
  }

  function markChosen() {
    for (const row of list.querySelectorAll(".song-row")) {
      const isChosen = row.dataset.id === chosenId;
      row.classList.toggle("chosen", isChosen);
      row.setAttribute("aria-current", isChosen);
      if (isChosen) row.scrollIntoView({ block: "nearest" });
    }
    const song = chosen();
    home.style.setProperty("--c", colorOf(song || { hue: 0 }));
  }

  function drawTonight() {
    const rows = plan.parts.map((place) => {
      const song = songs.find((s) => s.id === place.song_id);
      const name = make("span", "", [make("b", "", song.title), place.name]);
      const row = button("tonight-row", [name, make("i", "", percent(place.best_hit_pct))], (b) => play(song, place, b, true));
      keyed(row, `tonight ${song.id} ${place.start_s}`);
      row.style.setProperty("--c", colorOf(song));
      return row;
    });
    const startAll = (b) => play(songs.find((s) => s.id === plan.parts[0].song_id), plan.parts[0], b, true);
    if (rows.length) rows.push(button("btn-glass start-all", `Start all, ${plan.minutes} min`, startAll));
    else rows.push(make("p", "no-plan", "Nothing planned yet"));
    redraw(tonight, () => rows);
  }

  function drawBar() {
    const song = chosen();
    if (!song) {
      const welcome = make("div", "chosen-song wide", [songName("Add your first song"), make("p", "", "Use music you own or have permission to use.")]);
      return redraw(bar, () => welcome);
    }
    const about = make("div", "chosen-song", [songName(song.title), make("p", "", nextText(song))]);
    if (!isReady(song)) {
      const see = button("btn-glass main", ["View progress ", kbd("Space")], () => SongScreen.open(song.id));
      return redraw(bar, () => [about, actions(keyed(see, "open"))]);
    }
    const playButton = keyed(button("btn-glass main", ["Play ", kbd("Space")], (b) => play(song, song.next_up, b)), "play");
    const allParts = keyed(button("btn-glass", "All parts", () => SongScreen.open(song.id)), "open");
    redraw(bar, () => [about, partTiles(song), actions(playButton, allParts)]);
    bar.querySelector(".next")?.scrollIntoView({ block: "nearest", inline: "center" });
  }

  // Before the first song, the open space says how Apollo works
  function drawFirstTime() {
    const isFirst = songs.length === 0;
    home.classList.toggle("first-time", isFirst);
    redraw($("firstTime"), () => (isFirst ? firstTime() : []));
  }

  function firstTime() {
    const steps = [
      ["Add any song", "An audio or video file you already have."],
      ["Apollo finds the guitar", "It separates the guitar from the rest of the song."],
      ["It writes the tab", "Every note, with its string and fret."],
      ["You play along", "The band plays, and you take the guitar part."],
    ];
    return [
      button("add-first", [make("b", "", "Add songs"), "MP3, WAV or video file"], addSong),
      make("ol", "", steps.map(([name, text]) => make("li", "", [make("b", "", name), text]))),
      yourGuitar(),
    ];
  }

  function yourGuitar() {
    const name = App.settings().guitar_input;
    const setUp = keyed(button("btn-glass", name ? "Check it again" : "Set up now", () => Setup.open()), "guitar");
    return make("div", "your-guitar", [make("p", "", [make("b", "", "Your guitar"), name || "Not set up yet. It takes about a minute."]), setUp]);
  }

  const actions = (...buttons) => make("div", "bar-actions", buttons);

  // The song's name as big as fits. A very long one gets two smaller lines.
  function songName(title) {
    const h = make("h2", "", title);
    const pen = (songName.canvas ||= document.createElement("canvas")).getContext("2d");
    pen.font = '100px "Dela Gothic One"';
    const size = Math.min(NAME_SIZE, (NAME_WIDTH / pen.measureText(title).width) * 100);
    h.style.setProperty("--size", Math.max(NAME_SIZE_MIN, Math.floor(size)));
    h.classList.toggle("long", size < NAME_SIZE_MIN);
    h.title = title;
    return h;
  }

  function nextText(song) {
    if (song.status === "failed") return "This song could not be prepared";
    if (!isReady(song)) {
      // "Prepping · 25% · Separating guitar", or "Waiting for another song"
      const pieces = song.status_text.split(" · ");
      const step = song.steps.findIndex((s) => s.state !== "done") + 1;
      return pieces.length > 1 ? `${pieces.at(-1)}, step ${step} of ${song.steps.length}` : pieces[0];
    }
    if (!song.next_up) return "Ready to play";
    const { name, speed_pct: speed } = song.next_up;
    return `Next up: ${name} at ${speed === 100 ? "full" : speed + "%"} speed`;
  }

  // One tile for each part, filled up to its best score
  function partTiles(song) {
    const tiles = make("div", "parts");
    for (const part of song.parts) {
      const score = percent(part.best_hit_pct);
      const tile = keyed(button("part", [part.name, make("b", "", score)], (b) => play(song, part, b)), `part ${part.part_id}`);
      tile.style.setProperty("--p", part.best_hit_pct || 0);
      tile.classList.toggle("next", Boolean(song.next_up) && Words.isSamePlace(song.next_up, part));
      const easier = Words.easier(part);
      tile.title = part.best_hit_pct === null ? `${part.name}, not played yet` : `${part.name}, best ${score}${easier && ` ${easier}`}`;
      Dom.named(tile, `Play ${tile.title}`);
      tiles.append(tile);
    }
    return tiles;
  }

  // ---------------- Choosing a song ----------------

  function choose(id) {
    if (id === chosenId) return;
    chosenId = id;
    markChosen();
    drawBar();
  }

  // With a screen open, a song in the list opens there
  function pick(id) {
    if (Places.isOpen()) SongScreen.open(id);
    else choose(id);
  }

  function step(by) {
    const rows = shown();
    if (!rows.length) return;
    const at = rows.findIndex((s) => s.id === chosenId);
    const next = at < 0 ? 0 : (at + by + rows.length) % rows.length;
    choose(rows[next].id);
    if (home.contains(document.activeElement)) document.activeElement.blur();
  }

  home.addEventListener("wheel", (e) => {
    if (songs === null || Places.isOpen() || e.target.closest(".song-list, .parts, .tonight")) return;
    const now = performance.now();
    if (now - wheelAt < WHEEL_MS || Math.abs(e.deltaY) < 4) return;
    wheelAt = now;
    step(Math.sign(e.deltaY));
  }, { passive: true });

  // Keys on the home menu. Gives back true when it used the key.
  function onKey(e) {
    if (songs === null) return false;
    const by = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
    if (by) {
      step(by);
      return true;
    }
    // Space plays, unless it is meant for a button that has the keyboard focus
    const focused = document.activeElement;
    const onOtherButton = focused.matches("button") && !focused.matches(".song-row");
    if (e.key !== " " || onOtherButton) return false;
    bar.querySelector(".main")?.click();
    return true;
  }

  // ---------------- Opening things ----------------

  // place: a part, or null for the whole song
  function play(song, place, source, fromPlan = false) {
    Practice.start(song, place, source, { fromPlan });
  }

  async function addSong() {
    try {
      const result = await Bridge.call("import_song");
      if (result?.planned) return App.toast(result.planned);
      if (!result) return;                 // the file picker was closed
      if (result.error && !result.id) return App.toast(result.error, true);
      if (result.status === "ready") App.toast(`“${result.title}” is already in your songs.`);
      else App.toast(`Added “${result.title}”. Preparing it now.`);
      endSearch();
      chosenId = result.id;
      await refresh();
      markChosen();
      drawBar();
      if (Places.isOpen()) SongScreen.open(result.id);
    } catch (err) {
      App.toast("Could not add that file: " + err.message, true);
    }
  }

  // ---------------- The lesson plan ----------------

  const isPlanned = (id, part) => plan.parts.some((p) => p.song_id === id && Words.isSamePlace(p, part));

  // call: one of the plan_ calls in api.py
  async function changePlan(call, ...args) {
    const latest = await Bridge.call(call, ...args).catch((err) => ({ error: err.message }));
    if (latest.error) return App.toast(latest.error, true);
    take(latest);
  }

  // What comes after a part in the plan, as { song, place }, or null after the last one
  function nextInPlan(id, place) {
    const at = place.start_s === undefined ? -1 : plan.parts.findIndex((p) => p.song_id === id && Words.isSamePlace(p, place));
    const next = at < 0 ? null : plan.parts[at + 1];
    return next ? { song: songById(next.song_id), place: next } : null;
  }

  // ---------------- The menu ----------------

  function startSearch() {
    nav.classList.add("searching");
    $("searchBox").focus();
  }

  function endSearch() {
    nav.classList.remove("searching");
    $("searchBox").value = "";
    search();
  }

  function search() {
    searching = $("searchBox").value.trim().toLowerCase();
    if (songs === null) return;
    const found = shown();
    if (found.length && !found.some((s) => s.id === chosenId)) {
      chosenId = found[0].id;
      drawBar();
    }
    drawList();
  }

  $("searchBox").addEventListener("input", search);
  $("searchBox").addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      endSearch();
      $("searchBtn").focus();
    } else if (e.key === "Enter") {
      e.target.blur();                     // keep the found songs, and let Space play
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      step(e.key === "ArrowDown" ? 1 : -1);
    }
  });
  $("searchBox").addEventListener("blur", () => { if (!searching) endSearch(); });
  $("searchBtn").addEventListener("click", startSearch);
  $("songsBtn").addEventListener("click", () => {
    endSearch();
    Places.back();
  });
  $("addBtn").addEventListener("click", addSong);
  $("planBtn").addEventListener("click", () => PlanScreen.open());
  $("tunerBtn").addEventListener("click", () => TunerPanel.open());
  $("achievementsBtn").addEventListener("click", () => Achievements.open());
  $("settingsBtn").addEventListener("click", () => SettingsScreen.open());

  return {
    refresh, onKey, songById, chosen, choose, isPlanned, changePlan, nextInPlan,
    plan: () => plan,
    worthAdding: () => worthAdding,
  };
})();
