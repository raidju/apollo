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
  let chordMode = null;        // what the player picked here, or null for "as last time"
  let result = null;           // from Practice, until the player presses Done
  let renaming = null;         // the part_id whose name is being typed

  async function open(id, practiced = null) {
    // The home menu already knows a lot about the song, so show that at once
    song = { takes: [], accuracy_by_day: [], ...Home.songById(id) };
    result = practiced;
    chordMode = null;
    renaming = null;
    Places.show({
      id: "song", title: song.title, note: note(), color: colorOf(song), draw,
      onSpace: () => (result ? playAgain() : song.status === "ready" && playNext()),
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
    return song.last_played_at ? `Last played: ${when(song.last_played_at, false)}` : "Not played yet";
  }

  function draw() {
    if (song.status !== "ready") return Prep.draw(song);
    if (result) return Results.draw(song, result, { playAgain, done });
    return [nextUp(), make("div", "song-columns", [
      make("section", "", [head("Parts"), partList()]),
      make("section", "", [
        head("Recordings", song.takes.length ? named(button("btn-glass", "All", () => Listen.open(song)), "All recordings") : null), recordings(),
        head("Accuracy over time"), accuracyLine(song.accuracy_by_day),
      ]),
    ])];
  }

  function done() {
    result = null;
    Places.update();
  }

  const head = (title, control = null) => make("div", "song-head", [make("h3", "", title), control]);

  // ---------------- What to play next ----------------

  function nextUp() {
    const next = song.next_up;
    const picked = chordMode || next?.chord_mode || "as_played";
    const strip = choices("Chords", Object.entries(Words.CHORDS), picked, (value) => { chordMode = value; });
    const all = button(next ? "btn-glass" : "btn-glass main", "Play from the start", (b) => start(null, b));
    const play = next && keyed(button("btn-glass main", ["Play ", kbd("Space")], (b) => start(next, b)), "play next");
    const about = next
      ? [make("b", "", next.name), make("span", "", `Next up, at ${Words.speed(next.speed_pct)}`)]
      : [make("b", "", "Whole song")];
    return make("section", "next-up", [make("div", "next-name", about), strip, all, play]);
  }

  // ---------------- Parts ----------------

  function partList() {
    const list = make("ul", "part-rows", song.parts.map(partRow));
    list.setAttribute("aria-label", "Parts of this song");
    return list;
  }

  function partRow(part) {
    const track = make("span", "track", make("i"));
    track.style.setProperty("--p", part.best_hit_pct || 0);
    track.setAttribute("aria-hidden", "true");
    const score = make("b", "score", percent(part.best_hit_pct));
    const how = make("small", "", easier(part));
    how.title = how.textContent;
    const planned = Home.isPlanned(song.id, part);
    const plan = named(keyed(button("btn-glass", planned ? "In plan" : "Add to plan", () => togglePlan(part)), `plan ${part.part_id}`),
      `${part.name} in the lesson plan`);
    plan.setAttribute("aria-pressed", planned);
    const play = named(keyed(button("btn-glass", "Play", (b) => start(part, b)), `play ${part.part_id}`), `Play ${part.name}`);
    return make("li", "part-row", [renaming === part.part_id ? nameBox(part) : nameButton(part), track, score, how, plan, play]);
  }

  function nameButton(part) {
    const b = keyed(button("part-name", part.name, () => {
      renaming = part.part_id;
      Places.update();
      const box = document.querySelector(".part-row input");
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
    return make("ul", "", song.takes.slice(0, NEWEST_TAKES).map((take) => make("li", "take-row", [
      make("span", "", [make("b", "", take.name), make("small", "", when(take.played_at, false))]),
      make("b", "score", percent(take.hit_pct)),
      named(button("btn-glass", "Listen", () => Listen.open(song, take.take_id)), `Listen to ${take.name}, ${when(take.played_at)}`),
    ])));
  }

  // ---------------- Playing ----------------

  // place: a part, or null for the whole song
  function start(place, source) {
    Practice.start(song, place && { ...place, chord_mode: chordMode || place.chord_mode }, source, { chordMode });
  }

  function playNext() {
    start(song.next_up, document.getElementById("panelTitle"));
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
