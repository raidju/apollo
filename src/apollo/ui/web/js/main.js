// =====================================================================
// main.js: starts everything and handles the keyboard.
//   Esc  go back or close a panel     T  tuner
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
    if (e.key === "Escape") {
      if (TunerPanel.isOpen()) TunerPanel.close();
      else Places.back();
    } else if (e.key === "t" || e.key === "T") {
      TunerPanel.toggle();
    }
  });

  // The Apollo pill always goes home
  document.getElementById("homePill").addEventListener("click", () => {
    TunerPanel.close();
    Places.back();
  });

  document.fonts.ready.then(async () => {
    Background.start();
    const mode = await Bridge.ready;
    document.getElementById("modeNote").textContent =
      mode === "python" ? "Offline" : "Browser preview · fake songs";
    await Shelf.refresh().catch(() => {});   // the window must open even if the songs fail to load
    Shelf.rehearseZoom();
  });

  return { toast };
})();
