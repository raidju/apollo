// =====================================================================
// setup.js: setting up the guitar, in two steps.
//
//   Setup.open()                 which input is the guitar, then the timing
//   Setup.open({ step: "timing" })   only the timing check
//
// It opens from Settings, and once by itself before the first practice.
// Python does the listening (guitar_input.py) and the measuring
// (timing_check.py). This asks how it is going and moves the bars.
// =====================================================================

const Setup = (() => {
  const { make, button, keyed } = Dom;
  const POLL_MS = 50;
  const CLICKS = 8;
  const QUIET_MS = 8000;       // this long without a sound, and it says what to check
  const HEARD = 0.35;          // a bar this full is a note, not the noise of the room
  const HEADPHONES = "Use headphones, so the mic doesn’t pick up the song.";

  let now = null;              // everything about the setup that is open, or null

  // then(source) is what to do after the last step, with the button that was pressed.
  // thenName is what that button says.
  function open({ step = "input", then = Places.back, thenName = "Done" } = {}) {
    const me = { step: null, then, thenName, timer: null };
    Places.show({ id: "setup", title: "", menu: "settingsBtn", draw: () => (me.draw ? me.draw() : []), foot: () => me.foot?.(), onClose: () => close(me) });
    now = me;                  // after show(), which closes a setup that was open before
    if (!App.settings().guitar_asked) change("save_settings", { guitar_asked: true });
    if (step === "timing") goToTiming(me);
    else goToInputs(me);
  }

  function close(me) {
    clearTimeout(me.timer);
    if (now === me) now = null;
    Bridge.call(me.step === "timing" ? "timing_stop" : "inputs_close");
  }

  // The first practice ever goes through here. True if it opened instead.
  function askFirst(play) {
    if (App.settings().guitar_asked !== false) return false;
    open({ then: play, thenName: "Start playing" });
    return true;
  }

  const ask = (name, ...args) => Bridge.call(name, ...args).catch((err) => ({ error: err.message }));

  // Calls that give back the settings. False if it went wrong.
  async function change(name, ...args) {
    const latest = await ask(name, ...args);
    if (latest.error) App.toast(latest.error, true);
    else App.use(latest);
    return !latest.error;
  }

  // ---------------- Guitar input ----------------

  async function goToInputs(me) {
    Object.assign(me, { step: "input", inputs: null, error: null, rows: [], draw: () => drawInputs(me), foot: () => inputsFoot(me) });
    clearTimeout(me.timer);
    Places.update({ title: "Guitar input" });
    const answer = await ask("inputs_open");
    if (now !== me) return Bridge.call("inputs_close");      // closed while the inputs were starting
    me.error = answer.error || null;
    me.inputs = answer.inputs || [];
    me.quietSince = performance.now();
    const saved = App.settings().guitar_input;
    const usable = me.inputs.filter((input) => input.works);
    const start = usable.find((i) => i.name === (me.picked ?? saved)) || usable.find((i) => i.is_default) || usable[0];
    me.picked = start?.name ?? null;
    Places.update();
    if (!me.error) pollLevels(me, me.inputs);
  }

  function drawInputs(me) {
    if (me.error) return make("p", "lead", me.error);
    if (!me.inputs) return make("p", "lead", "Looking for your inputs…");

    me.heard = make("p", "sr-only");
    me.quiet = make("p", "setup-note", HEADPHONES);
    for (const status of [me.heard, me.quiet]) status.setAttribute("role", "status");
    me.rows = me.inputs.map((input) => inputRow(me, input));
    const list = make("div", "inputs", me.rows.map((row) => row.button));
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", "Guitar input");
    return [make("p", "lead", "Play a few notes and choose the input that moves."), list, me.heard];
  }

  function inputsFoot(me) {
    const lookAgain = keyed(button("btn-glass", "Look again", () => goToInputs(me)), "look again");
    if (me.error) {
      // Before the first practice, the song can be heard without a guitar
      const skip = me.then !== Places.back && keyed(button("btn-glass main", "Play without scores", (b) => me.then(b)), "leave");
      return make("div", "setup-buttons", [lookAgain, skip || null]);
    }
    if (!me.inputs) return null;
    const use = keyed(button("btn-glass main", "Continue", () => pick(me, use)), "continue");
    use.disabled = me.picked === null;
    return make("div", "setup-buttons", [me.quiet, lookAgain, use]);
  }

  function inputRow(me, input) {
    const hint = make("small");
    const level = make("i");
    const b = keyed(button("input-row", [
      level, make("span", "input-dot"), make("span", "input-name", [make("b", "", input.name), hint]),
    ], () => {
      me.picked = input.name;
      for (const row of me.rows) row.button.setAttribute("aria-pressed", row.button === b);
    }), `input ${input.name}`);
    b.setAttribute("aria-pressed", input.name === me.picked);
    b.disabled = !input.works;
    const row = { button: b, hint, level };
    showLevel(row, input);
    return row;
  }

  function showLevel(row, input) {
    row.level.style.transform = `scaleX(${Math.max(0.03, input.level)})`;
    const words = [];
    if (!input.works) words.push("Not available, another program may be using it");
    if (input.is_default) words.push("Default");
    if (input.channel > 1) words.push(`Input ${input.channel}`);
    const text = words.join(". ");
    if (row.hint.textContent !== text) row.hint.textContent = text;
  }

  // opened: the inputs it asks about. Look again opens them anew, and starts its own loop.
  async function pollLevels(me, opened) {
    const answer = await ask("inputs_levels");
    if (now !== me || me.step !== "input" || me.inputs !== opened) return;
    const inputs = answer.inputs || [];
    if (inputs.length === me.rows.length) inputs.forEach((input, i) => showLevel(me.rows[i], input));
    sayWhatIsHeard(me, inputs);
    me.timer = setTimeout(pollLevels, POLL_MS, me, opened);
  }

  // The bars are only for the eyes, so a screen reader gets the name of the loudest one
  function sayWhatIsHeard(me, inputs) {
    const loudest = inputs.reduce((a, b) => (b.level > a.level ? b : a), { level: 0 });
    if (loudest.level > HEARD) {
      const text = `Hearing ${loudest.name}`;
      if (me.heard.textContent !== text) me.heard.textContent = text;
      if (me.quiet.textContent !== HEADPHONES) me.quiet.textContent = HEADPHONES;
      me.quietSince = performance.now();
    } else if (performance.now() - me.quietSince > QUIET_MS && me.quiet.textContent === HEADPHONES) {
      me.quiet.textContent = "No guitar heard. Check the cable, the volume and the microphone permission.";
    }
  }

  async function pick(me, use) {
    use.disabled = true;       // a second press would find the inputs already closed
    const isSaved = await change("inputs_pick", me.picked);
    use.disabled = false;
    if (isSaved && now === me) goToTiming(me);
  }

  // ---------------- Check your timing ----------------

  function goToTiming(me) {
    clearTimeout(me.timer);
    Object.assign(me, { step: "timing", check: null, isRunning: false, draw: () => drawTiming(me), foot: () => timingFoot(me) });
    Places.update({ title: "Check your timing" });
    document.getElementById("panelTitle").focus({ preventScroll: true });   // a new step, so it is read out
  }

  function drawTiming(me) {
    const words = make("p", "lead", timingWords(me));
    words.setAttribute("role", "status");
    me.beats = Array.from({ length: CLICKS }, () => make("i"));
    const beats = make("div", "beats", me.beats);
    beats.setAttribute("aria-hidden", "true");
    if (me.check) showBeats(me);
    return make("div", "stands", [words, beats]);
  }

  function timingFoot(me) {
    const { check, isRunning } = me;
    const isDone = typeof check?.latency_ms === "number";
    const start = (style, name) => keyed(button(style, name, () => startClicks(me)), "start");
    const leave = (style, name) => keyed(button(style, name, (b) => me.then(b)), "leave");
    let buttons = [leave("btn-glass", "Skip"), start("btn-glass main", check ? "Try again" : "Start")];
    if (isRunning) buttons = [button("btn-glass main", "Stop", () => stopClicks(me))];
    else if (isDone) buttons = [start("btn-glass", "Try again"), leave("btn-glass main", me.thenName)];
    return make("div", "setup-buttons", buttons);
  }

  function timingWords({ check, isRunning }) {
    const failed = check?.error || check?.problem;
    if (failed && !isRunning) return failed;
    if (typeof check?.latency_ms !== "number") return `Play a note on each of the ${CLICKS} clicks.`;
    const ms = check.latency_ms;
    if (ms === 0) return "No delay found.";
    if (ms < 0) return `Notes arrive ${-ms} ms early. This is now corrected.`;
    return `Notes arrive ${ms} ms late. This is now corrected.`;
  }

  // late_ms is counted from the click, and a box is as wide as the time between two clicks
  function showBeats({ beats, check }) {
    beats.forEach((beat, i) => {
      const late = check.late_ms?.[i] ?? null;
      beat.classList.toggle("sounded", i < check.clicks);
      beat.classList.toggle("hit", late !== null);
      if (late !== null) beat.style.setProperty("--at", `${50 + (100 * late) / check.gap_ms}%`);
    });
  }

  async function startClicks(me) {
    Object.assign(me, { check: null, isRunning: true });
    Places.update();
    const check = await ask("timing_start");
    if (now !== me) return Bridge.call("timing_stop");       // closed while the sound was starting
    take(me, check);
  }

  async function pollClicks(me) {
    const check = await ask("timing_status");
    if (now === me && me.isRunning) take(me, check);
  }

  async function take(me, check) {
    if (!me.isRunning) return Bridge.call("timing_stop");    // Stop was pressed while the sound was starting
    if (!check) return stopClicks(me);
    me.check = check;
    if (!check.finished && !check.error) {
      showBeats(me);
      me.timer = setTimeout(pollClicks, POLL_MS, me);
      return;
    }
    me.isRunning = false;
    Places.update();
    if (typeof check.latency_ms === "number") App.use(await ask("get_settings"));
  }

  function stopClicks(me) {
    clearTimeout(me.timer);
    Object.assign(me, { check: null, isRunning: false });
    Bridge.call("timing_stop");
    Places.update();
  }

  return { open, askFirst };
})();
