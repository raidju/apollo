// =====================================================================
// settings.js: the Settings screen, and Privacy, which opens from it.
// Every change is saved right away (settings.py).
// =====================================================================

const SettingsScreen = (() => {
  const { make, button, named, keyed, toggle, confirmed } = Dom;

  const TIMING_STEP_MS = 5;
  const PRACTICE = [
    ["start_on_first_note", "Start on your first note"],
    ["wait_when_stopped", "Wait when you stop"],
    ["go_back_on_misses", "Go back after missed notes"],
    ["slow_down", "Slow down automatically"],
  ];

  let settings = {};
  let suggested = null;        // a timing Apollo worked out from the last practice

  async function open() {
    settings = App.settings();
    Places.show({ id: "settings", title: "Settings", menu: "settingsBtn", draw });
    const [latest, status] = await Promise.all([Bridge.call("get_settings"), Bridge.call("practice_status")]).catch(() => [settings, null]);
    settings = latest;
    suggested = status?.suggested_latency_ms ?? null;
    if (Places.isOpen("settings")) Places.update();
  }

  async function save(changes) {
    const latest = await Bridge.call("save_settings", changes).catch((err) => ({ error: err.message }));
    if (latest.error) App.toast(latest.error, true);
    else settings = latest;
    App.use(settings);
    if (Places.isOpen("settings")) Places.update();
  }

  const flip = (id, name) => toggle(name, Boolean(settings[id]), (on) => save({ [id]: on }));

  function draw() {
    return make("div", "two-columns", [
      make("div", "", [
        group("Sound", [guitar(), timing(), suggestion()]),
        group("Recording", [
          flip("record_practice", "Record your practice"),
          line("Delete recordings", confirmed("btn-glass", "Delete all", "Delete every recording?", deleteAll)),
        ]),
        group("General", [
          line("Appearance", named(keyed(button("btn-glass", "Change", Appearance.open), "look"), "Change the appearance")),
          line("Privacy", named(keyed(button("btn-glass", "View", openPrivacy), "privacy"), "View privacy")),
        ]),
      ]),
      make("div", "", [
        group("Hands-free practice", [flip("hands_free", "Hands-free"), ...PRACTICE.map(handsFree)]),
        group("Keyboard", [flip("letter_keys", "Shortcut keys (T, R, S)")]),
      ]),
    ]);
  }

  const group = (title, rows) => make("section", "group", [make("h3", "", title), ...rows]);
  const line = (name, ...controls) => make("div", "setting", [make("b", "", name), make("div", "setting-controls", controls)]);

  // These only matter while hands-free is on. They stay in place, so nothing jumps.
  function handsFree([id, name]) {
    const row = flip(id, name);
    row.lastChild.disabled = !settings.hands_free;
    row.classList.toggle("off", !settings.hands_free);
    return row;
  }

  function guitar() {
    const name = make("span", "value", settings.guitar_input || "Default");
    name.title = name.textContent;
    const change = button("btn-glass", "Change", () => Setup.open({ then: open }));
    return line("Guitar input", name, named(keyed(change, "guitar"), "Change the guitar input"));
  }

  function timing() {
    const ms = Math.round(settings.latency_ms || 0);
    const change = (by, sign, words) => named(keyed(button("btn-glass square", sign, () => save({ latency_ms: ms + by })), words), words);
    const now = make("span", "value ms", `${ms} ms`);
    now.setAttribute("role", "status");
    const check = named(keyed(button("btn-glass", "Check", () => Setup.open({ step: "timing", then: open })), "timing"), "Check your timing");
    return line("Timing", change(-TIMING_STEP_MS, "−", "Correct less delay"), now, change(TIMING_STEP_MS, "+", "Correct more delay"), check);
  }

  // Only when the last practice shows that the timing is off
  function suggestion() {
    const ms = suggested === null ? null : Math.round(suggested);
    if (ms === null || Math.abs(ms - settings.latency_ms) < TIMING_STEP_MS) return null;
    const use = named(button("btn-glass", "Use", () => save({ latency_ms: ms })), `Use ${ms} ms`);
    return line("Suggested timing", make("span", "value", `${ms} ms`), use);
  }

  async function deleteAll(b) {
    const answer = await Bridge.call("delete_every_take").catch((err) => ({ error: err.message }));
    if (answer.error) return App.toast(answer.error, true);
    b.blur();
    App.toast(answer.deleted ? `Deleted ${Words.count(answer.deleted, "recording")}.` : "There were no recordings.");
  }

  // ---------------- Privacy ----------------

  function openPrivacy() {
    Places.show({
      id: "privacy", title: "Privacy", menu: "settingsBtn", draw: drawPrivacy,
      buttons: [button("btn-glass", "Back to Settings", open)],
    });
  }

  function drawPrivacy() {
    const about = (title, text) => make("section", "", [make("h3", "", title), make("p", "", text)]);
    const text = make("div", "privacy", [
      about("Everything stays on this computer", "Apollo has no accounts and no ads. It doesn’t send your songs, your playing or your scores anywhere."),
      about("The microphone", "It is on only while you practice, use the tuner or set up your guitar. While you practice, it listens for the notes you play. It can also pick up other people in the room."),
      about("Recordings", "Recording is off until you turn it on. When it is on, a Recording sign shows while you play. Apollo keeps your last 5 runs of each song, plus any you star."),
      about("What Apollo saves", "The songs you add and the tab made from them, your scores, your lesson plan, your achievements and your settings."),
      about("Deleting your data", "Remove this song, on an open song, deletes everything about that song. Delete all, in Settings, deletes every recording. You can also delete Apollo’s folder."),
      about("Where it is saved", settings.songs_folder || "In Apollo’s songs folder."),
    ]);
    return text;
  }

  return { open };
})();
