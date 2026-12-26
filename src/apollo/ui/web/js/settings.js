// =====================================================================
// settings.js: the Settings screen, and Privacy, which opens from it.
// Every change is saved right away (settings.py).
// =====================================================================

const SettingsScreen = (() => {
  const { make, button, named, keyed, toggle, confirmed } = Dom;

  const TIMING_STEP_MS = 5;
  const PRACTICE = [
    ["start_on_first_note", "Start on your first note", "When off, Apollo counts you in."],
    ["wait_when_stopped", "Wait when you stop", "The song pauses until you play again."],
    ["go_back_on_misses", "Go back after missed notes", "Replays the last few seconds."],
    ["slow_down", "Slow down automatically", "When off, use the Slow down button."],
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

  const flip = (id, name, hint) => toggle(name, hint, Boolean(settings[id]), (on) => save({ [id]: on }));

  function draw() {
    return make("div", "two-columns", [
      make("div", "", [
        group("Sound", [guitar(), timing(), suggestion()]),
        group("Recording", [
          flip("record_practice", "Record your practice", "Keeps your last 5 runs of each song, plus any you star. They stay on this computer."),
          line("Delete recordings", "Deletes them from every song. Your scores are kept.", confirmed("btn-glass", "Delete all", "Delete every recording?", deleteAll)),
          line("Privacy", "What Apollo saves, and where it is kept.", named(keyed(button("btn-glass", "View", openPrivacy), "privacy"), "View privacy")),
        ]),
        group("Display", [
          line("Appearance", `Launch: ${launchText()}`, named(keyed(button("btn-glass", "Change", Appearance.open), "look"), "Change the appearance")),
        ]),
      ]),
      make("div", "", [
        group("Hands-free practice", [
          flip("hands_free", "Hands-free", "The song follows your playing."),
          ...(settings.hands_free ? PRACTICE.map((row) => flip(...row)) : []),
        ]),
        group("Keyboard", [
          flip("letter_keys", "Letter shortcuts", "T opens the tuner, R restarts and S slows down."),
        ]),
      ]),
    ]);
  }

  const group = (title, rows) => make("section", "group", [make("h3", "", title), ...rows]);
  const line = (name, hint, control) => make("div", "setting", [make("div", "", [make("b", "", name), make("small", "", hint)]), control]);

  function launchText() {
    if (settings.skip_launch) return "skipped";
    return settings.launch_turns ? "a different one each time" : Appearance.nameOf(settings.launch);
  }

  function guitar() {
    const change = button("btn-glass", "Change", () => Setup.open({ then: open }));
    return line("Guitar input", settings.guitar_input || "This computer’s default", named(keyed(change, "guitar"), "Change the guitar input"));
  }

  function timing() {
    const ms = Math.round(settings.latency_ms || 0);
    const change = (by, sign, words) => named(keyed(button("btn-glass square", sign, () => save({ latency_ms: ms + by })), words), words);
    const check = named(keyed(button("btn-glass", "Check", () => Setup.open({ step: "timing", then: open })), "timing"), "Check your timing");
    const buttons = make("div", "row", [change(-TIMING_STEP_MS, "−", "Correct less delay"), change(TIMING_STEP_MS, "+", "Correct more delay"), check]);
    const row = line("Timing", `Corrects ${ms} ms of delay.`, buttons);
    row.querySelector("small").setAttribute("role", "status");
    return row;
  }

  // Only when the last practice shows that the timing is off
  function suggestion() {
    const ms = suggested === null ? null : Math.round(suggested);
    if (ms === null || Math.abs(ms - settings.latency_ms) < TIMING_STEP_MS) return null;
    return line("From your last practice", `${ms} ms fits how you played.`, button("btn-glass", `Use ${ms} ms`, () => save({ latency_ms: ms })));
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
