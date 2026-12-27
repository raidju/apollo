// =====================================================================
// home.js: the home menu. Your songs in big type, the chosen song's parts
// along the bottom, and tonight's plan on the right. Appearance can put the songs
// on the left edge instead (home-side.js).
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
  const NAME_SIZE = 150;       // units (see edges.js): the chosen song's name, and how far
  const NAME_SIZE_MIN = 26;    // it may shrink to fit
  const NAME_LINE = 1.08;      // how tall one line of it is (home.css)
  const FEW_SONGS = 3;         // this few leave the chosen one room to grow (home.css)
  const ROW = 56;              // units: a song in the list, and the chosen one (home.css)
  const CHOSEN_ROW = 158;
  const CHOSEN_ROW_MOST = 500;
  const BAR = 214;             // units: the bar along the bottom. In a tall window with only a few
  const BAR_MOST = 300;        // songs it grows, so there is this much space left above it
  const SPACE_ABOVE = 590;
  const PLAN_ROW = 100;        // units: a part in tonight's plan, and the rest of that glass
  const PLAN_REST = 188;

  let songs = null;            // null until the first list arrives
  let plan = { parts: [], minutes: 0, made_by_player: false };
  let worthAdding = [];        // parts the plan could use, for the lesson plan screen
  let chosenId = null;
  let isSide = false;          // the songs are on the left edge, not in the middle
  let searching = "";
  let pollTimer = null;
  let isAdding = false;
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
    if (songs.length === 0) drawBar();         // the guitar may have been set up
    pollLater(failed ? refresh : pollStatus, failed);
  }

  // `latest` is what home() in api.py gives back
  function take(latest) {
    const isSame = JSON.stringify([latest.songs, latest.tonight, latest.worth_adding]) === JSON.stringify([songs, plan, worthAdding]);
    if (isSame) return;
    if (songs === null && latest.continue) chosenId = latest.continue.song_id;
    const finished = latest.songs.filter((s) => isReady(s) && songs?.find((old) => old.id === s.id)?.status === "prepping");
    if (finished.length && !Places.isAway()) App.toast(`“${finished[0].title}” is ready to play.`);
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
    home.classList.toggle("side", isSide && songs.length > 0);
    drawList();
    drawTonight();
    drawBar();
    drawFirstTime();
    home.dataset.drawn = "yes";            // the packaged app's self-check waits for this
  }

  function putSongsOnSide(next) {
    if (next === isSide) return;
    isSide = next;
    if (songs !== null) draw();
  }

  function drawList() {
    const isFew = shown().length <= FEW_SONGS;
    placeGlass();              // first: it decides how much room the names have
    const space = nameSpace(isFew);
    const rows = shown().map((song) => {
      const marks = { ready: percent(song.score_pct), failed: "!" };
      const row = keyed(button("song-row", [
        make("span", "", song.title), " ", make("b", "", marks[song.status] || "…"), " ", make("small", "", nextText(song)), " ", make("em", "", lengthText(song)),
      ], () => pick(song.id)), `song ${song.id}`);
      row.dataset.id = song.id;
      row.style.setProperty("--c", colorOf(song));
      row.style.setProperty("--size", nameSize(song.title, space));
      row.title = song.title;
      const score = isReady(song) ? `, ${percent(song.score_pct)}` : "";
      Dom.named(row, `${[song.title + score, nextText(song), lengthText(song)].filter(Boolean).join(". ")}${song.score_pct === null ? "" : `. Average best ${percent(song.score_pct)}`}`);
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
    }
    scrollToChosen();
    const song = chosen();
    home.style.setProperty("--c", colorOf(song || { hue: 0 }));
  }

  // On the menu the chosen song goes near the middle, with a whole row at the top. Its row
  // is still growing, so where it ends up is worked out here.
  function scrollToChosen(isSmooth = true) {
    const at = [...list.children].findIndex((row) => row.dataset.id === chosenId);
    if (at < 0) return;
    if (isSide || Places.isOpen()) return list.children[at].scrollIntoView({ block: "nearest" });
    const unit = unitPx();
    const seen = list.clientHeight / unit;
    const middle = at * ROW + CHOSEN_ROW / 2 - seen / 2;
    const last = (list.children.length - 1) * ROW + CHOSEN_ROW - seen;
    const rows = Math.max(0, Math.min(Math.round(middle / ROW), Math.ceil(last / ROW)));
    list.scrollTo({ top: rows * ROW * unit, behavior: isSmooth && !Background.reduceMotion.matches ? "smooth" : "instant" });
  }

  const unitPx = () => home.querySelector(".unit").getBoundingClientRect().width / 100;

  // How tall the glass is. A short plan fits in the bar along the bottom. For a longer
  // one, the glass turns up on the right.
  function placeGlass() {
    const isFew = shown().length <= FEW_SONGS;
    const barTall = isFew ? Math.max(BAR, Math.min(BAR_MOST, window.innerHeight / unitPx() - SPACE_ABOVE)) : BAR;
    const parts = plan.parts.length;
    const planTall = PLAN_REST + parts * PLAN_ROW;
    list.classList.toggle("few", isFew);
    home.classList.toggle("low-plan", parts < 2 || planTall - 30 <= barTall);
    Object.assign(home.dataset, { bar: barTall, tonight: planTall });      // for js/edges.js
    home.style.setProperty("--bar", barTall);
    home.style.setProperty("--tonight", planTall);
    Edges.draw();
  }

  window.addEventListener("resize", () => {
    if (songs?.length) drawList();
  });

  function drawTonight() {
    const rows = plan.parts.map((place) => {
      const song = songs.find((s) => s.id === place.song_id);
      const name = make("span", "", [make("b", "", song.title), plan.parts.length === 1 ? `${place.name}, ${plan.minutes} min` : place.name]);
      const row = button("tonight-row", [name, make("i", "", percent(place.best_hit_pct))], (b) => play(song, place, b, true));
      keyed(row, `tonight ${song.id} ${place.start_s}`);
      row.style.setProperty("--c", colorOf(song));
      return row;
    });
    const startAll = (b) => play(songs.find((s) => s.id === plan.parts[0].song_id), plan.parts[0], b, true);
    if (rows.length > 1 || (rows.length && isSide)) rows.push(button("btn-glass start-all", `Start all, ${plan.minutes} min`, startAll));
    else if (!rows.length) rows.push(make("p", "no-plan", "No plan yet"));
    redraw(tonight, () => rows);
  }

  function drawBar() {
    const song = chosen();
    if (!song) {
      const name = App.settings().guitar_input;     // before the first song, the guitar can be set up here
      const setUp = keyed(button("btn-glass", name ? "Change" : "Set up", () => Setup.open()), "guitar");
      const guitar = make("div", "chosen-song wide", [make("h2", "", "Your guitar"), make("p", "", name || "Not set up")]);
      const sample = keyed(button("btn-glass", "Add a sample song", (b) => addSample(b)), "sample");
      return redraw(bar, () => [guitar, actions(Dom.named(setUp, `${setUp.textContent} your guitar`), sample)]);
    }
    if (!isReady(song)) {
      const track = make("div", "track", make("i"));
      track.style.setProperty("--p", song.percent);
      const left = song.status === "prepping" ? Prep.timeLeft(song) : "";
      const about = isSide
        ? HomeSide.about(song, [nextText(song), left].filter(Boolean).join(". "))
        : make("div", "chosen-song", [make("h2", "", nextText(song)), track, make("p", "", left)]);
      const see = button("btn-glass main", ["View progress ", kbd("Space")], () => SongScreen.open(song.id));
      const guitar = song.status === "prepping" ? [Prep.guitarButton()].filter(Boolean) : [];
      return redraw(bar, () => [about, actions(keyed(see, "open"), ...guitar)]);
    }
    const playButton = keyed(button("btn-glass main", ["Play ", kbd("Space")], (b) => play(song, song.next_up, b)), "play");
    const allParts = keyed(button("btn-glass", "All parts", () => SongScreen.open(song.id)), "open");
    const parts = isSide
      ? [HomeSide.about(song, nextText(song)), HomeSide.partTiles(song, (part, b) => play(song, part, b))]
      : [partColumns(song)];
    redraw(bar, () => [...parts, actions(playButton, allParts)]);
    bar.querySelector(".next")?.scrollIntoView({ block: "nearest", inline: "center" });
  }

  // Before the first song, the open space is one big button to add songs
  function drawFirstTime() {
    const isFirst = songs.length === 0;
    home.classList.toggle("first-time", isFirst);
    redraw($("firstTime"), () => (isFirst ? firstTime() : []));
    Edges.draw();
  }

  function firstTime() {
    const add = button("add-first", [make("b", "", "Add songs"), "MP3, WAV or video file"], addSong);
    add.insertAdjacentHTML("afterbegin", '<svg aria-hidden="true"><polygon/></svg>');   // its shape, from edges.js
    add.append(make("small", "", "Use music you own or have permission to use."));
    return add;
  }

  const actions = (...buttons) => make("div", "bar-actions", buttons);

  // How wide and tall the chosen song's name may be, in units
  function nameSpace(isFew) {
    const unit = unitPx();
    const row = isFew ? Math.min(CHOSEN_ROW_MOST, list.clientHeight / unit - (shown().length - 1) * ROW) : CHOSEN_ROW;
    return { width: list.clientWidth / unit - 132, height: row - (isFew ? 122 : 70) };
  }

  // The biggest size at which all of the name fits
  const pen = document.createElement("canvas").getContext("2d");
  function nameSize(title, { width, height }) {
    pen.font = '100px "Dela Gothic One"';
    const words = title.split(/(?<=[\s-])/).map((word) => pen.measureText(word).width / 100);
    for (let size = NAME_SIZE; size > NAME_SIZE_MIN; size -= 2) {
      let lines = 1;
      let used = 0;
      for (const word of words) {
        const wide = word * size;
        if (used && used + wide > width) {
          lines++;
          used = 0;
        }
        lines += Math.ceil(wide / width) - 1;      // a word longer than a line is broken
        used += wide % width;
      }
      const isBroken = words.some((word) => word * size > width);
      if (lines * size * NAME_LINE <= height && (!isBroken || size <= 60)) return size;
    }
    return NAME_SIZE_MIN;
  }

  // "4 parts, 3:20"
  function lengthText(song) {
    if (!song.parts?.length) return "";
    const seconds = Math.round(song.parts.at(-1).end_s);
    return `${Words.count(song.parts.length, "part")}, ${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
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

  function partColumns(song) {
    return PartColumns.draw(song, (part) => ({
      key: `part ${part.part_id}`, name: `Play ${part.name}`,
      isPicked: Boolean(song.next_up) && Words.isSamePlace(song.next_up, part),
      onPress: (b) => play(song, part, b),
    }));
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
    if (songs === null || Places.isOpen() || e.target.closest(isSide ? ".song-list, .parts, .tonight" : ".columns, .tonight")) return;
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

  // The player picks one or more files. Each is copied in turn, and the first one is chosen.
  async function addSong() {
    if (isAdding) return;
    isAdding = true;
    const added = [];
    const problems = [];
    try {
      const paths = await Bridge.call("pick_songs");
      if (paths.planned) return App.toast(paths.planned);
      for (const path of paths) {
        App.toast(`Adding ${path.split(/[\\/]/).at(-1)}`);
        const song = await Bridge.call("import_path", path).catch((err) => ({ error: err.message }));
        if (song.id) added.push(song);
        else problems.push(song.error);
      }
      if (added.length) await showAdded(added[0]);
      if (problems.length) App.toast(problems.join(" "), true);
      else if (added.length > 1) App.toast(`Added ${added.length} songs. Preparing them now.`);
      else if (added.length) App.toast(added[0].status === "ready" ? `“${added[0].title}” is already in your songs.` : `Added “${added[0].title}”. Preparing it now.`);
    } catch (err) {
      App.toast("Could not open the file picker: " + err.message, true);
    } finally {
      isAdding = false;
    }
  }

  async function addSample(b) {
    b.disabled = true;
    const song = await Bridge.call("add_sample_song").catch((err) => ({ error: err.message }));
    b.disabled = false;
    if (song.error && !song.id) return App.toast(song.error, true);
    await showAdded(song);
  }

  async function showAdded(song) {
    endSearch();
    chosenId = song.id;
    await refresh();
    markChosen();
    drawBar();
    if (Places.isOpen()) SongScreen.open(song.id);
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
    refresh, onKey, putSongsOnSide, scrollToChosen, songById, chosen, choose, isPlanned, changePlan, nextInPlan,
    plan: () => plan,
    worthAdding: () => worthAdding,
  };
})();
