// =====================================================================
// plan.js: the lesson plan. Apollo picks one until the player changes it
// (plan.py). Pick a part, and the foot moves it up, moves it down or removes it.
// =====================================================================

const PlanScreen = (() => {
  const { make, button, named, keyed, kbd } = Dom;
  const { colorOf, percent, easier, count } = Words;

  let pickedKey = null;        // the first part, until the player picks one

  function open() {
    Places.show({ id: "plan", title: "Tonight’s plan", note: note(), menu: "planBtn", draw, foot, onSpace: () => start() });
  }

  function update() {
    if (Places.isOpen("plan")) Places.update({ note: note() });
  }

  function note() {
    const { parts, minutes } = Home.plan();
    return parts.length ? `${count(parts.length, "part")}, ${minutes} min` : "";
  }

  const keyOf = (part) => `${part.song_id} ${part.start_s}`;
  const nameOf = (part) => `${Home.songById(part.song_id).title}, ${part.name}`;
  const pickedPart = () => Home.plan().parts.find((part) => keyOf(part) === pickedKey) || Home.plan().parts[0];

  function draw() {
    const { parts, made_by_player: isMine } = Home.plan();
    const adding = Home.worthAdding();
    const list = make("div", "plan-parts", parts.map(planPart));
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", "Parts in the plan");
    return make("div", "song-page", [
      make("section", "song-main", parts.length ? list : make("p", "lead", isMine ? "Your plan is empty" : "No songs ready yet")),
      make("section", "song-side", [
        adding.length ? make("div", "song-head", make("h3", "", "Suggested")) : null,
        adding.length ? make("ul", "", adding.map(addRow)) : null,
        isMine ? button("btn-glass push-down", "Use the suggested plan", () => Home.changePlan("plan_reset")) : null,
      ]),
    ]);
  }

  function foot() {
    const { parts } = Home.plan();
    const part = pickedPart();
    if (!part) return null;
    const at = parts.indexOf(part);
    const change = (call, ...more) => Home.changePlan(call, part.song_id, part.start_s, part.end_s, ...more);
    const up = named(keyed(button("btn-glass", "Move up", () => change("plan_move", -1)), "up"), `Move up: ${nameOf(part)}`);
    const down = named(keyed(button("btn-glass", "Move down", () => change("plan_move", 1)), "down"), `Move down: ${nameOf(part)}`);
    up.disabled = at === 0;
    down.disabled = at === parts.length - 1;
    const remove = named(keyed(button("btn-glass", "Remove", () => change("plan_remove")), "remove"), `Remove ${nameOf(part)} from the plan`);
    return [
      make("div", "foot-name", [make("h3", "", Home.songById(part.song_id).title), make("p", "", part.name)]),
      up, down, remove, keyed(button("btn-glass main", ["Start the plan ", kbd("Space")], start), "start"),
    ];
  }

  // A band, filled up to the best score like the columns of a song
  function planPart(part) {
    const song = Home.songById(part.song_id);
    const b = keyed(button("plan-part", [
      make("i"), make("span", "", [make("b", "", song.title), " ", make("small", "", [part.name, easier(part)].join(" "))]), " ", make("em", "", percent(part.best_hit_pct)),
    ], () => {
      pickedKey = keyOf(part);
      Places.update();
    }), `planned ${keyOf(part)}`);
    b.setAttribute("aria-pressed", part === pickedPart());
    b.style.setProperty("--c", colorOf(song));
    b.style.setProperty("--p", part.best_hit_pct || 0);
    return named(b, `${[`${nameOf(part)} ${easier(part)}`.trim(), percent(part.best_hit_pct)].join(", ")}${part.best_hit_pct === null ? "" : ". Best score"}`);
  }

  function addRow(part) {
    const song = Home.songById(part.song_id);
    const add = named(button("btn-glass small", "Add", () => Home.changePlan("plan_add", part.song_id, part.start_s, part.end_s)), `Add ${nameOf(part)} to the plan`);
    const row = make("li", "plan-row", [make("span", "", [make("b", "", song.title), make("small", "", `${part.name}, ${bestText(part)}`)]), add]);
    row.style.setProperty("--c", colorOf(song));
    return row;
  }

  function bestText(part) {
    if (part.best_hit_pct === null) return "Not played yet";
    return `${percent(part.best_hit_pct)} ${easier(part)}`.trim();
  }

  function start(source = document.getElementById("panelTitle")) {
    const first = Home.plan().parts[0];
    if (first) Practice.start(Home.songById(first.song_id), first, source, { fromPlan: true });
  }

  return { open, update };
})();
