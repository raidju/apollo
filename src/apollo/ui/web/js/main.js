// =====================================================================
// main.js: starts everything and handles the keyboard.
//   Esc    go back or close a panel     T  tuner
//   Space  play the chosen song         arrows  choose another song
// =====================================================================

const App = (() => {
  const toastEl = document.getElementById("toast");
  let toastTimer = null;

  // A short message at the bottom of the window
  function toast(message, isError = false) {
    toastEl.textContent = message;
    toastEl.classList.toggle("error", isError);
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove("show"), 4000);
  }

  document.addEventListener("keydown", (e) => {
    if (e.target.matches("input, textarea")) return;
    if (Launch.isPlaying()) {
      e.preventDefault();      // any key skips it
      Launch.skip();
    } else if (e.key === "Escape") {
      if (TunerPanel.isOpen()) TunerPanel.close();
      else Places.back();
    } else if (e.key === "t" || e.key === "T") {
      TunerPanel.toggle();
    } else if (!Places.isOpen() && !e.ctrlKey && !e.metaKey && !e.altKey && Home.onKey(e)) {
      e.preventDefault();
    }
  });

  // The Apollo logo always goes home
  document.getElementById("homePill").addEventListener("click", () => {
    TunerPanel.close();
    Places.back();
  });

  document.fonts.ready.then(async () => {
    Background.start();
    Edges.draw();
    await Home.refresh().catch(() => {});   // the window must open even if the songs fail to load
    const settings = await Bridge.call("get_settings").catch(() => ({}));
    Launch.use(settings);
    Places.warmUp();
  });

  return { toast };
})();
