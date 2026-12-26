// =====================================================================
// plan.js: the lesson plan. Apollo picks one until the player changes it
// (plan.py). Each part can move up, move down or go.
// =====================================================================

const PlanScreen = (() => {
  const { make, button, named, keyed } = Dom;
  const { colorOf, percent, easier, count } = Words;

  function open() {
    Places.show({ id: "plan", title: "Tonight’s plan", note: note(), menu: "planBtn", draw, onSpace: () => start() });
  }

  function update() {
    if (Places.isOpen("plan")) Places.update({ note: note() });
  }

  function note() {
    const { parts, minutes } = Home.plan();
    return parts.length ? `${count(parts.length, "part")}, about ${minutes} minutes` : "";
  }

  function draw() {
    const { parts, made_by_player: isMine } = Home.plan();
    const adding = Home.worthAdding();
    return [
      parts.length ? list(parts.map((part, i) => planRow(part, i, parts.length)))
        : make("p", "lead", isMine ? "Your plan is empty. Add parts from an open song, or let Apollo pick." : "Nothing to plan yet. Once a song is ready, Apollo picks what to work on."),
      adding.length ? make("h3", "", "Worth adding") : null,
      adding.length ? list(adding.map(addRow)) : null,
      isMine ? make("div", "row", button("btn-glass", "Let Apollo pick", () => Home.changePlan("plan_reset"))) : null,
      parts.length ? button("btn-glass main wide push-down", "Start the plan", start) : null,
    ];
  }

  const list = (rows) => make("ul", "plan-rows", rows);
  const keyOf = (part) => `${part.song_id} ${part.start_s}`;

  function planRow(part, i, howMany) {
    const { row, name } = partRow(part, bestText(part));
    const change = (call, ...more) => Home.changePlan(call, part.song_id, part.start_s, part.end_s, ...more);
    const up = named(keyed(button("btn-glass square", "↑", () => change("plan_move", -1)), `up ${keyOf(part)}`), `Move ${name} up`);
    const down = named(keyed(button("btn-glass square", "↓", () => change("plan_move", 1)), `down ${keyOf(part)}`), `Move ${name} down`);
    up.disabled = i === 0;
    down.disabled = i === howMany - 1;
    row.append(make("span", "quiet", "6 min"), up, down, named(button("btn-glass", "Remove", () => change("plan_remove")), `Remove ${name} from the plan`));
    return row;
  }

  function addRow(part) {
    const { row, name } = partRow(part, bestText(part));
    row.append(named(button("btn-glass", "Add", () => Home.changePlan("plan_add", part.song_id, part.start_s, part.end_s)), `Add ${name} to the plan`));
    return row;
  }

  function bestText(part) {
    if (part.best_hit_pct === null) return "Not played yet";
    return `Best so far ${percent(part.best_hit_pct)}${easier(part) && `, ${easier(part)}`}`;
  }

  function partRow(part, text) {
    const song = Home.songById(part.song_id);
    const name = `${song.title}, ${part.name}`;
    const row = make("li", "plan-row", make("span", "plan-name", [make("b", "", name), make("small", "", text)]));
    row.style.setProperty("--c", colorOf(song));
    return { row, name };
  }

  function start(source = document.getElementById("panelTitle")) {
    const first = Home.plan().parts[0];
    if (first) Practice.start(Home.songById(first.song_id), first, source, { fromPlan: true });
  }

  return { open, update };
})();
