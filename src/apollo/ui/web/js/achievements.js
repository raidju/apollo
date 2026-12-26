// =====================================================================
// achievements.js: what the player has earned, and what each one unlocks.
// The rules are in achievements.py. No points, levels or streaks.
// =====================================================================

const Achievements = (() => {
  const { make, button } = Dom;

  let rows = [];

  async function open() {
    rows = [];
    Places.show({ id: "achievements", title: "Achievements", menu: "achievementsBtn", draw });
    const answer = await Bridge.call("list_achievements").catch((err) => ({ error: err.message }));
    if (!Places.isOpen("achievements")) return;
    if (answer.error) return App.toast(answer.error, true);
    rows = answer.achievements;
    const earned = rows.filter((a) => a.earned_at).length;
    Places.update({ note: `${earned} of ${rows.length}` });
    if (rows.some((a) => a.is_new)) {
      await Bridge.call("achievements_seen");
      Launch.use(await Bridge.call("get_settings"));   // a new launch can be used right away
    }
  }

  function draw() {
    if (!rows.length) return make("p", "quiet", "");
    return [
      make("ul", "achievements", rows.map(row)),
      make("div", "row push-down", button("btn-glass", "Choose your launch in Appearance", Appearance.open)),
    ];
  }

  function row(a) {
    const mark = make("i");
    mark.setAttribute("aria-hidden", "true");
    const reward = a.earned_at
      ? [`${a.launch_name} unlocked`, make("br"), Words.when(a.earned_at, false)]
      : [`Unlocks ${a.launch_name}`, a.need > 1 ? progress(a) : null];
    return make("li", a.earned_at ? "earned" : "", [
      mark, make("span", "", [make("b", "", a.name), make("small", "", a.how)]), make("em", "", reward),
    ]);
  }

  function progress(a) {
    const bar = make("span", "track", make("i"));
    bar.style.setProperty("--p", (100 * a.have) / a.need);
    bar.setAttribute("role", "img");
    bar.setAttribute("aria-label", `${Math.floor(a.have)} of ${a.need}`);
    return bar;
  }

  return { open };
})();
