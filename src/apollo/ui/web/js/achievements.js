// =====================================================================
// achievements.js: what the player has earned, and what each one unlocks.
// The rules are in achievements.py. No points, levels or streaks.
// =====================================================================

const Achievements = (() => {
  const { make, button, keyed } = Dom;

  let rows = [];

  async function open() {
    rows = [];
    Places.show({ id: "achievements", title: "Achievements", menu: "achievementsBtn", draw, foot });
    const answer = await Bridge.call("list_achievements").catch((err) => ({ error: err.message }));
    if (!Places.isOpen("achievements")) return;
    if (answer.error) return App.toast(answer.error, true);
    rows = answer.achievements;
    Places.update();
    if (rows.some((a) => a.is_new)) {
      await Bridge.call("achievements_seen");
      Launch.use(await Bridge.call("get_settings"));   // a new launch can be used right away
    }
  }

  function draw() {
    if (!rows.length) return make("p", "quiet", "");
    const list = make("ul", "achievements", rows.map(tile));
    list.classList.toggle("many", rows.length > 6);
    return list;
  }

  function foot() {
    if (!rows.length) return null;
    return [
      make("div", "foot-name", make("h3", "", `${rows.filter((a) => a.earned_at).length} of ${rows.length} earned`)),
      keyed(button("btn-glass main", "Choose a launch", Appearance.open), "look"),
    ];
  }

  // Filled when it is earned, and before that as far as the player has come
  function tile(a) {
    const reward = a.earned_at ? [make("span", "", a.launch_name), make("span", "", Words.when(a.earned_at, false))] : `Unlocks ${a.launch_name}`;
    const li = make("li", a.earned_at ? "earned" : "", [progress(a), make("b", "", a.name), make("span", "", a.how), make("small", "", reward)]);
    li.style.setProperty("--p", a.earned_at ? 100 : (100 * a.have) / a.need);
    return li;
  }

  function progress(a) {
    const fill = make("i");
    if (!a.earned_at && a.need > 1) {
      fill.setAttribute("role", "img");
      fill.setAttribute("aria-label", `${Math.floor(a.have)} of ${a.need}`);
    }
    return fill;
  }

  return { open };
})();
