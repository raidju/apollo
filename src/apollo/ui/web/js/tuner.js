// =====================================================================
// tuner.js: the tuner. T opens and closes it from anywhere.
// While open, it asks Python for a reading every 50 ms and moves the mark.
// The pitch maths is all in Python (pitch.py and tuner.py).
// =====================================================================

const TunerPanel = (() => {
  const { make } = Dom;
  const POLL_MS = 50;
  const SAY_MS = 1500;         // how often a screen reader may hear the tuning
  const STRINGS = ["E", "A", "D", "G", "B", "E"];
  const NEAR = 15;             // cents: closer than this is only "a little" off

  let timer = null;
  let timesOpened = 0;         // so readings asked for before a close don't start a second loop
  let saidAt = 0;
  let parts = null;

  const isOpen = () => Places.isOpen("tuner");

  async function open() {
    const opening = ++timesOpened;
    Places.show({ id: "tuner", title: "Tuner", menu: "tunerBtn", draw, onClose: stop });
    const result = await Bridge.call("tuner_start").catch((err) => ({ error: err.message }));
    if (opening !== timesOpened) return;
    if (!isOpen()) return Bridge.call("tuner_stop");   // closed while the mic was starting
    if (result?.error) showError(result.error);
    else poll(opening);
  }

  function stop() {
    timesOpened++;
    clearTimeout(timer);
    Bridge.call("tuner_stop");
  }

  const toggle = () => (isOpen() ? Places.back() : open());

  function draw() {
    const mark = make("i", "tuner-mark");
    const meter = make("div", "tuner-meter", [make("i", "tuner-middle"), mark]);
    parts = {
      note: make("div", "tuner-note", "–"),
      words: make("p", "tuner-words", "Play one string"),
      mark,
      meter,
      strings: STRINGS.map((name) => make("span", "", name)),
      said: make("p", "sr-only"),
    };
    parts.said.setAttribute("role", "status");
    for (const part of [parts.note, parts.words, meter]) part.setAttribute("aria-hidden", "true");   // `said` has it, slower
    const strings = make("div", "tuner-strings", parts.strings);
    strings.setAttribute("aria-hidden", "true");
    const ends = make("div", "meter-ends", ["Flat", "In tune", "Sharp"].map((name) => make("span", "", name)));
    ends.setAttribute("aria-hidden", "true");
    const box = make("div", "tuner silent", [parts.note, parts.words, meter, ends, strings, parts.said]);
    parts.box = box;
    say("Play one string");
    return box;
  }

  async function poll(opening) {
    const reading = await Bridge.call("tuner_reading").catch((err) => ({ error: err.message }));
    if (!isOpen() || opening !== timesOpened) return;
    if (reading?.error) return showError(reading.error);
    show(reading);
    timer = setTimeout(poll, POLL_MS, opening);
  }

  function showError(message) {
    show(null);
    parts.words.textContent = message;
    say(message);
  }

  function say(text) {
    const now = performance.now();
    if (parts.said.textContent === text || now - saidAt < SAY_MS) return;
    saidAt = now;
    parts.said.textContent = text;
  }

  // reading: { note, cents, string, in_tune } or null when nothing clear is playing
  function show(reading) {
    parts.box.classList.toggle("silent", !reading);
    parts.box.classList.toggle("in-tune", Boolean(reading?.in_tune));
    parts.strings.forEach((s, i) => s.classList.toggle("near", i === reading?.string));
    parts.mark.style.left = `${50 + Math.max(-50, Math.min(50, reading?.cents || 0))}%`;   // the whole width is -50 to +50 cents
    const note = reading ? reading.note.replace(/-?\d+$/, "") : "–";
    const words = reading ? wordsFor(reading) : "Play one string";
    if (parts.note.textContent !== note) parts.note.textContent = note;
    if (parts.words.textContent !== words) parts.words.textContent = words;
    if (reading) say(`${note}. ${words}`);
  }

  function wordsFor({ cents, in_tune: inTune }) {
    if (inTune) return "In tune";
    const much = Math.abs(cents) < NEAR ? "A little" : "Too";
    return cents > 0 ? `${much} sharp. Loosen it${much === "Too" ? "." : " slightly."}` : `${much} flat. Tighten it${much === "Too" ? "." : " slightly."}`;
  }

  return { open, toggle, isOpen };
})();
