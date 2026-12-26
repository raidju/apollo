// =====================================================================
// bridge.js: the page's only way to talk to Python.
//
//   const songs = await Bridge.call("list_songs");
//
// Inside the Apollo window, calls go to api.py through pywebview.
// Opened in a normal browser, it uses the fake data in fake.js instead,
// so anyone can work on the look without Python or a mic.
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

  return { call, ready };
})();
