// =====================================================================
// tuner.js: the Tuner panel. T opens and closes it from anywhere.
// While open, it asks Python for a reading every 50 ms and moves the
// needle. The pitch maths is all in Python (pitch.py and tuner.py).
// =====================================================================

const TunerPanel = (() => {
  const panel = document.getElementById("tuner");
  const noteEl = document.getElementById("tunerNote");
  const centsEl = document.getElementById("tunerCents");
  const needle = document.getElementById("needle");
  const errorEl = document.getElementById("tunerError");
  const chips = [...document.querySelectorAll(".string-chip")];
  const button = document.getElementById("tunerBtn");
  const POLL_MS = 50;
  let timer = null;

  const isOpen = () => panel.classList.contains("open");

  async function open() {
    panel.classList.add("open");
    button.setAttribute("aria-pressed", "true");
    const result = await Bridge.call("tuner_start");
    errorEl.textContent = result && result.error ? result.error : "";
    if (!errorEl.textContent) poll();
  }

  function close() {
    panel.classList.remove("open");
    button.setAttribute("aria-pressed", "false");
    clearTimeout(timer);
    Bridge.call("tuner_stop");
    show(null);
  }

  const toggle = () => (isOpen() ? close() : open());

  async function poll() {
    if (!isOpen()) return;
    show(await Bridge.call("tuner_reading"));
    timer = setTimeout(poll, POLL_MS);
  }

  // reading: { note, cents, string, in_tune } or null when nothing clear is playing
  function show(reading) {
    panel.classList.toggle("silent", !reading);
    panel.classList.toggle("in-tune", !!(reading && reading.in_tune));
    if (!reading) {
      noteEl.textContent = "–";
      centsEl.textContent = "Play one string";
      needle.style.left = "50%";
      chips.forEach((c) => c.classList.remove("near", "tuned"));
      return;
    }
    noteEl.textContent = reading.note;
    const sign = reading.cents > 0 ? "+" : "";
    centsEl.textContent = reading.in_tune ? "In tune" : `${sign}${reading.cents} cents`;
    const clamped = Math.max(-50, Math.min(50, reading.cents));
    needle.style.left = 50 + clamped + "%";   // -50..+50 cents across the full width
    chips.forEach((c, i) => {
      c.classList.toggle("near", i === reading.string && !reading.in_tune);
      c.classList.toggle("tuned", i === reading.string && reading.in_tune);
    });
  }

  button.addEventListener("click", toggle);
  return { toggle, close, isOpen };
})();
