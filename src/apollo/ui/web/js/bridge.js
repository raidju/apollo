// =====================================================================
// bridge.js: the page's only way to talk to Python.
//
//   const songs = await Bridge.call("list_songs");
//
// Inside the Apollo window, calls go to api.py through pywebview.
// Opened in a normal browser, it uses fake songs and a fake tuner
// instead, so anyone can work on the look without Python or a mic.
// =====================================================================

const Bridge = (() => {
  // Apollo's window serves the page over http, so there it waits for Python
  // however long that takes. Opened as a file in a browser, it uses fake data.
  // It must never guess: a slow start would show fake songs in the real app.
  const openedAsFile = location.protocol === "file:";
  const ready = new Promise((resolve) => {
    if (openedAsFile) return resolve("fake");
    if (window.pywebview && window.pywebview.api) return resolve("python");
    window.addEventListener("pywebviewready", () => resolve("python"));
  });

  async function call(name, ...args) {
    const mode = await ready;
    if (mode === "python") return window.pywebview.api[name](...args);
    if (!(name in Fake)) return { planned: "not in the fake data yet" };
    return Fake[name](...args);
  }

  // ---------------- Fake data for browser work ----------------
  const started = Date.now();
  const STEP_NAMES = ["File", "Split", "Notes", "Tab"];
  const LABELS = ["Importing", "Separating guitar", "Finding notes", "Writing tab"];

  function fakeSong(id, title, hue, doneSteps) {
    const steps = STEP_NAMES.map((name, i) => ({
      name, state: i < doneSteps ? "done" : i === doneSteps ? "running" : "pending",
    }));
    const percent = Math.round((100 * doneSteps) / 4);
    const ready = doneSteps >= 4;
    return {
      id, title, hue, percent, steps, error: null,
      status: ready ? "ready" : "prepping",
      status_text: ready ? "Ready · 0 lessons" : `Prepping · ${percent}% · ${LABELS[doneSteps]}`,
    };
  }

  const Fake = {
    list_songs() {
      // One song finishes a step every 4 seconds, so the prepping look can be checked
      const prepped = Math.min(4, 1 + Math.floor((Date.now() - started) / 4000));
      return [
        fakeSong("a1", "Blackbird (my take)", 330, 4),
        fakeSong("b2", "Dawson's riff demo", 220, 4),
        fakeSong("c3", "Wonderwall", 80, prepped),
        fakeSong("d4", "Aarav's bass line", 160, 4),
      ];
    },
    song_status(id) { return Fake.list_songs().find((s) => s.id === id); },
    import_song() { return { planned: "In the real app this opens the file picker" }; },
    retry_prep() { return { planned: "In the real app this preps the song again" }; },
    tuner_start() { return { error: null }; },
    tuner_stop() { return null; },
    tuner_reading() {
      // A string that drifts in and out of tune around A2
      const t = (Date.now() - started) / 1000;
      const cents = Math.round(18 * Math.sin(t * 0.7));
      return { note: "A2", cents, string: 1, in_tune: Math.abs(cents) <= 5 };
    },
  };

  return { call, ready };
})();
