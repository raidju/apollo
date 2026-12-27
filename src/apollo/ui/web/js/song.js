// =====================================================================
// song.js: an open song. Its parts with best scores, accuracy over time and
// recordings. Right after practice, how it went is on top.
// A song that isn't ready shows its prep steps instead (prep.js).
// =====================================================================

const SongScreen = (() => {
  const { make, button, named, keyed, kbd, choices } = Dom;
  const { colorOf, percent, easier, when } = Words;

  const NEWEST_TAKES = 3;      // the others are behind All

  let song = null;             // from song(id)
  let pickedId = null;         // the part_id the foot is about
  let chordMode = null;        // what the player picked here, or null for "as last time"
  let result = null;           // from Practice, until the player presses Done
  let renaming = null;         // the part_id whose name is being typed

  async function open(id, practiced = null) {
    // The home menu already knows a lot about the song, so show that at once
    song = { takes: [], accuracy_by_day: [], ...Home.songById(id) };
    result = practiced;
    pickedId = null;
    chordMode = null;
    renaming = null;
    Places.show({
      id: "song", title: song.title, note: note(), color: colorOf(song), draw, foot,
      onSpace: () => (result ? playAgain() : song.status === "ready" && start(pickedPart(), document.getElementById("panelTitle"))),
      onClose: () => { result = null; },
      buttons: buttons(),
    });
    Home.choose(id);
    await reload();
  }

  async function reload() {
    const id = song.id;
    const latest = await Bridge.call("song", id).catch((err) => ({ error: err.message }));
    if (!Places.isOpen("song") || song.id !== id) return;
    if (latest.error && !latest.id) return App.toast(latest.error, true);
    show(latest);
  }

  function show(latest) {
    const isChanged = latest.status !== song.status;
    song = latest;
    if (renaming !== null) return;           // drawing now would lose what the player typed
    Places.update({ note: note(), ...(isChanged ? { buttons: buttons() } : {}) });
  }

  // While a song is prepping, Prep.draw has the button to remove it
  const buttons = () => (song.status === "ready" ? [Prep.removeButton(song)] : []);

  function note() {
    if (song.status !== "ready") return "";
    if (result) return `${result.name} at ${Words.speed(result.best.run.speed_pct)}`;
    return song.last_played_at ? `Last played: ${when(song.last_played_at, false)}` : "Not played yet";
  }

  function draw() {
    if (song.status !== "ready") return Prep.draw(song);
    if (result) return Results.draw(result);
    return make("div", "song-page", [
      make("section", "song-main", [
        make("div", "song-head", [chords(), button("btn-glass", "Play from the start", (b) => start(null, b))]), partList(),
      ]),
      make("section", "song-side", [
        head("Recordings", song.takes.length ? named(button("btn-glass small", "All", () => Listen.open(song)), "All recordings") : null), recordings(),
        head("Accuracy over time"), accuracyLine(song.accuracy_by_day),
      ]),
    ]);
  }

  function foot() {
    if (song.status !== "ready") return null;
    return result ? Results.actions(song, result, playAgain, done) : partActions(pickedPart());
  }

  function done() {
    result = null;
    Places.update({ note: note() });
  }

  const head = (title, control = null) => make("div", "song-head", [make("h3", "", title), control]);

  // How the chords are played, in any part
  function chords() {
    const picked = chordMode || pickedPart()?.chord_mode || "as_played";
    return choices("Chords", Object.entries(Words.CHORDS), picked, (value) => { chordMode = value; });
  }

  // ---------------- Parts ----------------
  // Each part is a column, as wide as it is long and filled up to its best score. The
  // picked one can be played, planned and renamed in the foot. It starts at what is next.

  function pickedPart() {
    const next = song.next_up && song.parts.find((p) => Words.isSamePlace(p, song.next_up));
    return song.parts.find((p) => p.part_id === pickedId) || next || song.parts[0] || null;
  }

  function partList() {
    const list = make("div", "columns", song.parts.map(partColumn));
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", "Parts of this song");
    // A song with many parts scrolls sideways
    queueMicrotask(() => list.querySelector("[aria-pressed=true]")?.scrollIntoView({ block: "nearest", inline: "nearest" }));
    return list;
  }

  function partColumn(part) {
    const score = percent(part.best_hit_pct);
    const how = easier(part);
    const b = keyed(button("column", [
      make("i"), make("b", "", score), make("span", "", part.name), make("small", "", how.replace(/^at /, "")),
    ], () => pick(part)), `column ${part.part_id}`);
    b.style.setProperty("--p", part.best_hit_pct || 0);
    b.style.setProperty("--long", Math.max(1, part.end_s - part.start_s));
    b.title = part.name;
    b.setAttribute("aria-pressed", part === pickedPart());
    return named(b, `${part.name}, ${part.best_hit_pct === null ? "not played yet" : `best ${score} ${how}`}`.trim());
  }

  function pick(part) {
    pickedId = part.part_id;
    Places.update();
  }

  function partActions(part) {
    if (!part) return null;
    const best = part.best_hit_pct === null ? "Not played yet" : `Best ${percent(part.best_hit_pct)} ${easier(part)}`;
    const planned = Home.isPlanned(song.id, part);
    const plan = named(keyed(button("btn-glass", planned ? "In your plan" : "Add to plan", () => togglePlan(part)), `plan ${part.part_id}`),
      `${part.name} in the lesson plan`);
    plan.setAttribute("aria-pressed", planned);
    const play = named(keyed(button("btn-glass main", ["Play ", kbd("Space")], (b) => start(part, b)), `play ${part.part_id}`), `Play ${part.name}`);
    return [make("div", "foot-name", [renaming === part.part_id ? nameBox(part) : nameButton(part), make("p", "", best)]), plan, play];
  }

  function nameButton(part) {
    const b = keyed(button("part-name", [make("span", "", part.name), make("i")], () => {
      renaming = part.part_id;
      Places.update();
      const box = document.querySelector(".foot-name input");
      box.focus();
      box.select();
    }), `name ${part.part_id}`);
    b.title = `Rename ${part.name}`;
    return named(b, `${part.name}. Rename`);
  }

  function nameBox(part) {
    const box = make("input");
    box.value = part.name;
    box.maxLength = 40;
    box.dataset.key = `name ${part.part_id}`;   // so the focus goes back to the name after
    box.setAttribute("aria-label", `New name for ${part.name}`);
    let isDone = false;
    async function finish(save) {
      if (isDone) return;
      isDone = true;
      renaming = null;
      const name = box.value.trim();
      Places.update();
      if (!save || !name || name === part.name) return;
      change(await Bridge.call("save_part", song.id, name, part.start_s, part.end_s));
    }
    box.addEventListener("keydown", (e) => {
      if (e.key !== "Enter" && e.key !== "Escape") return;
      e.preventDefault();                       // or Enter would also press the name, and open this again
      finish(e.key === "Enter");
    });
    box.addEventListener("blur", () => finish(true));
    return box;
  }

  function change(latest) {
    if (latest.error && !latest.id) return App.toast(latest.error, true);
    if (Places.isOpen("song") && latest.id === song.id) show(latest);
  }

  async function togglePlan(part) {
    const remove = Home.isPlanned(song.id, part);
    await Home.changePlan(remove ? "plan_remove" : "plan_add", song.id, part.start_s, part.end_s);
    if (Places.isOpen("song")) Places.update();
  }

  // ---------------- Accuracy over time ----------------

  const LINE_W = 400;
  const LINE_H = 92;

  function accuracyLine(days) {
    if (!days.length) return make("p", "quiet", "No scores yet");
    const last = Math.round(days.at(-1).hit_pct);
    if (days.length === 1) return make("p", "quiet", `${last}% on your first day`);
    const y = (pct) => LINE_H - 4 - (pct / 100) * (LINE_H - 8);
    const points = days.map((day, i) => `${(i / (days.length - 1)) * LINE_W},${y(day.hit_pct)}`);
    const box = make("div", "accuracy");
    box.innerHTML = `<svg viewBox="0 0 ${LINE_W} ${LINE_H}" preserveAspectRatio="none" role="img">
      <path d="M0 ${y(0)}H${LINE_W}M0 ${y(50)}H${LINE_W}M0 ${y(100)}H${LINE_W}"/><polyline points="${points.join(" ")}"/></svg>`;
    box.firstChild.setAttribute("aria-label",
      `Accuracy went from ${Math.round(days[0].hit_pct)}% to ${last}% over ${days.length} days of practice`);
    return box;
  }

  // ---------------- Recordings ----------------

  function recordings() {
    if (!song.takes.length) return make("p", "quiet", "No recordings yet");
    return make("ul", "", song.takes.slice(0, NEWEST_TAKES).map((take) => make("li", "", named(
      button("take-open", [
        make("i"), make("span", "", [make("b", "", take.name), make("small", "", when(take.played_at, false))]), make("b", "score", percent(take.hit_pct)),
      ], () => Listen.open(song, take.take_id)),
      `Listen to ${take.name}, ${when(take.played_at)}, ${percent(take.hit_pct)}`,
    ))));
  }

  // ---------------- Playing ----------------

  // place: a part, or null for the whole song
  function start(place, source) {
    Practice.start(song, place && { ...place, chord_mode: chordMode || place.chord_mode }, source, { chordMode });
  }

  function playAgain(changes = {}) {
    Practice.start(song, { ...result.place, ...changes }, document.getElementById("panelTitle"), { fromPlan: result.fromPlan });
  }

  return {
    open,
    reload: () => Places.isOpen("song") && !result && reload(),
    openId: () => (Places.isOpen("song") || Places.isOpen("listen") ? song?.id : null),
  };
})();
