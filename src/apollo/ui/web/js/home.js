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

  const POLL_MS = 1000;
  const WHEEL_MS = 110;        // one song per notch, however fast the wheel spins
  const NAME_SIZE = 62;        // units (see edges.js): the song name's size, and how far
  const NAME_SIZE_MIN = 28;    // it may shrink so a long name still fits
  const NAME_WIDTH = 350;
  // Soft on purpose: brighter ones were turned down
  const COLORS = ["#dc5a8c", "#d89a5a", "#afc765", "#52b89b", "#6c8fdc", "#9279d4"];

  let songs = null;            // null until the first list arrives
  let plan = { parts: [], minutes: 0 };
  let chosenId = null;
  let searching = "";
  let pollTimer = null;
  let wheelAt = 0;

  // ---------------- Small helpers ----------------

  // Text goes in with textContent, so a song title can never inject HTML
  function make(tag, className, text) {
    const e = document.createElement(tag);
    if (className) e.className = className;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function button(className, text, onClick) {
    const b = make("button", className, text);
    b.type = "button";
    b.addEventListener("click", () => onClick(b));
    return b;
  }

  const colorOf = (song) => COLORS[Math.floor((song.hue / 360) * COLORS.length) % COLORS.length];
  const percent = (score) => (score === null || score === undefined ? "New" : `${Math.round(score)}%`);
  const isReady = (song) => song.status === "ready";
  const chosen = () => songs.find((s) => s.id === chosenId);
  const shown = () => songs.filter((s) => s.title.toLowerCase().includes(searching));

  // ---------------- Getting the songs ----------------

  // Everything about every song. While songs prep, `pollStatus` keeps up with less work.
  async function refresh() {
    clearTimeout(pollTimer);
    let failed = false;
    try {
      const latest = await Bridge.call("home");
      if (songs === null || JSON.stringify([latest.songs, latest.tonight]) !== JSON.stringify([songs, plan])) {
        const isFirst = songs === null;
        songs = latest.songs;
        plan = latest.tonight;
        if (isFirst && latest.continue) chosenId = latest.continue.song_id;
        draw();
      }
    } catch {
      failed = true;           // keep what is on screen, and ask again
      if (songs === null) {
        songs = [];
        draw();
      }
    }
    pollLater(failed ? refresh : pollStatus, failed);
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
    if (!same) return refresh();           // a song was added or finished: get its parts too
    const updated = songs.map((s) => ({ ...s, ...now.get(s.id) }));
    if (JSON.stringify(updated) !== JSON.stringify(songs)) {
      songs = updated;
      draw();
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
    home.dataset.drawn = "yes";            // the packaged app's self-check waits for this
  }

  // Redraw `box`, and put the keyboard focus back on the same button
  function replace(box, ...children) {
    const focused = [...box.querySelectorAll("button")].indexOf(document.activeElement);
    box.replaceChildren(...children);
    if (focused >= 0) box.querySelectorAll("button")[focused]?.focus();
  }

  function drawList() {
    const rows = shown().map((song) => {
      const row = button("song-row", undefined, () => choose(song.id));
      row.dataset.id = song.id;
      row.style.setProperty("--c", colorOf(song));
      row.title = song.title;
      const marks = { ready: percent(song.score_pct).replace("%", ""), failed: "!" };
      row.append(make("span", "", song.title), make("b", "", marks[song.status] || "…"));
      return row;
    });
    if (!rows.length) rows.push(make("p", "no-songs", songs.length ? "No song with that name" : "No songs yet"));
    replace(list, ...rows);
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
    home.style.setProperty("--c", song ? colorOf(song) : COLORS[0]);
  }

  function drawTonight() {
    const rows = plan.parts.map((place) => {
      const song = songs.find((s) => s.id === place.song_id);
      const row = button("tonight-row", undefined, (b) => play(song, place, b));
      row.style.setProperty("--c", colorOf(song));
      const name = make("span");
      name.append(make("b", "", song.title), place.name);
      row.append(name, make("i", "", percent(place.best_hit_pct)));
      return row;
    });
    const startAll = (b) => play(songs.find((s) => s.id === plan.parts[0].song_id), plan.parts[0], b);
    if (rows.length) rows.push(button("btn-glass start-all", `Start all, ${plan.minutes} min`, startAll));
    else rows.push(make("p", "no-plan", "Nothing planned yet"));
    replace(tonight, ...rows);
  }

  function drawBar() {
    const song = chosen();
    if (!song) {
      const welcome = make("div", "chosen-song");
      welcome.append(songName("Add your first song"), make("p", "", "An MP3, WAV or video. Apollo writes the guitar tab."));
      return replace(bar, welcome, actions(button("btn-glass main", "Add songs", addSong)));
    }
    const about = make("div", "chosen-song");
    about.append(songName(song.title), make("p", "", nextText(song)));
    if (!isReady(song)) {
      return replace(bar, about, actions(button("btn-glass main", "See what’s happening", (b) => openPrep(song, b))));
    }
    const playButton = button("btn-glass main", "Play ", (b) => play(song, song.next_up, b));
    playButton.append(make("kbd", "", "Space"));
    const allParts = button("btn-glass", "All parts", (b) => openSong(song, b));
    replace(bar, about, partTiles(song), actions(playButton, allParts));
    bar.querySelector(".next")?.scrollIntoView({ block: "nearest", inline: "center" });
  }

  function actions(...buttons) {
    const box = make("div", "bar-actions");
    box.append(...buttons);
    return box;
  }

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
    if (song.status === "failed") return "This one didn’t finish";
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
      const tile = button("part", part.name, (b) => play(song, part, b));
      const score = percent(part.best_hit_pct);
      tile.style.setProperty("--p", part.best_hit_pct || 0);
      tile.classList.toggle("next", song.next_up?.start_s === part.start_s && song.next_up?.end_s === part.end_s);
      tile.append(make("b", "", score));
      // A best score can come from a slowed run, so say at what speed it was
      tile.title = part.best_hit_pct === null
        ? `${part.name}, not played yet`
        : `${part.name}, best ${score} at ${part.best_speed_pct}% speed`;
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

  function step(by) {
    const rows = shown();
    if (!rows.length) return;
    const at = rows.findIndex((s) => s.id === chosenId);
    const next = at < 0 ? 0 : (at + by + rows.length) % rows.length;
    choose(rows[next].id);
    if (home.contains(document.activeElement)) document.activeElement.blur();
  }

  home.addEventListener("wheel", (e) => {
    if (songs === null || e.target.closest(".song-list, .parts, .tonight")) return;
    const now = performance.now();
    if (now - wheelAt < WHEEL_MS || Math.abs(e.deltaY) < 4) return;
    wheelAt = now;
    step(Math.sign(e.deltaY));
  }, { passive: true });

  // After a mouse click, the button lets go of the keyboard, so Space plays the song
  home.addEventListener("click", (e) => {
    if (e.detail > 0 && document.activeElement.matches("button")) document.activeElement.blur();
  });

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

  // The practice and song screens are not built yet, so these only open the place they go.
  function play(song, place, source) {
    openPlace(song, source, place ? place.name : "Whole song", "The practice screen isn’t built yet.");
  }

  function openSong(song, source) {
    openPlace(song, source, "All parts", "The song screen isn’t built yet.");
  }

  function openPlace(song, source, kicker, note) {
    const render = (inner) => inner.append(make("p", "opened-note", note));
    Places.open(source, { kicker, title: song.title, hue: song.hue, render });
  }

  function openPrep(song, source) {
    const render = (inner) => Prep.render(inner, song);
    Places.open(source, { kicker: "Getting ready", title: song.title, hue: song.hue, render });
  }

  async function addSong() {
    try {
      const result = await Bridge.call("import_song");
      if (result && result.planned) return App.toast(result.planned);
      if (!result) return;                 // the file picker was closed
      if (result.status === "ready") App.toast(`“${result.title}” is already in your songs.`);
      else App.toast(`Added “${result.title}”. Prepping has started.`);
      endSearch();
      chosenId = result.id;
      await refresh();
      markChosen();
      drawBar();
    } catch (err) {
      App.toast("Could not add that file: " + err.message, true);
    }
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
  $("songsBtn").addEventListener("click", endSearch);
  $("addBtn").addEventListener("click", addSong);
  $("planBtn").addEventListener("click", () => App.toast("The lesson plan screen isn’t built yet."));
  $("settingsBtn").addEventListener("click", () => App.toast("The settings screen isn’t built yet."));

  // Warm up the launch while the start cover is still up (see places.js)
  function rehearseLaunch() {
    const steps = ["done", "running", "failed", "pending"].map((state) => ({ name: "File", state }));
    return Places.rehearse(bar.querySelector(".main") || bar, (inner) => inner.append(Prep.flowchart(steps)));
  }

  return { refresh, rehearseLaunch, onKey };
})();
