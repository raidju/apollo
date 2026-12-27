// =====================================================================
// main.js: starts everything and handles the keyboard.
//   Esc    close what is open           T  tuner
//   Space  play the chosen song         arrows  choose another song
// The practice stage has its own keys (practice.js).
// =====================================================================

const App = (() => {
  const toastEl = document.getElementById("toast");
  const $ = (id) => document.getElementById(id);
  let toastTimer = null;
  let settings = {};           // the latest from get_settings()

  // A short message at the bottom of the window. Longer ones stay longer.
  function toast(message, isError = false) {
    toastEl.textContent = message;
    toastEl.classList.toggle("error", isError);
    toastEl.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toastEl.classList.remove("show"), Math.max(4000, message.length * 80));
  }

  // Only for screen readers
  function say(message) {
    $("said").textContent = message;
  }

  // Settings that change how the page itself behaves
  function use(latest) {
    settings = latest;
    Launch.use(settings);
    Background.holdStill(settings.still_background);
    Home.putSongsOnSide(Boolean(settings.songs_on_side));
  }

  const letterKeys = () => settings.letter_keys !== false;

  document.addEventListener("keydown", (e) => {
    if (e.ctrlKey || e.metaKey || e.altKey) return;
    if (Launch.isPlaying()) {
      e.preventDefault();      // any key skips it
      return Launch.skip();
    }
    if (e.target.matches("input:not([type=range]), textarea")) return;
    const isUsed = Practice.isOpen() ? Practice.onKey(e) : onKey(e);
    if (isUsed) e.preventDefault();
  });

  function onKey(e) {
    const focused = document.activeElement;
    if (e.key === "Escape") Places.back();
    else if (letterKeys() && e.key.toLowerCase() === "t") TunerPanel.toggle();
    else if (!Places.isOpen()) return Home.onKey(e);
    else if (e.key === " " && !focused.matches("button, input")) Places.pressSpace();
    else return false;
    return true;
  }

  // After a mouse click, a button lets go of the keyboard, so Space plays the song again
  document.addEventListener("click", (e) => {
    const focused = document.activeElement;
    if (e.detail > 0 && focused.matches("button") && !focused.dataset.keepsFocus) focused.blur();
  });

  // The Apollo logo always goes home
  $("homePill").addEventListener("click", () => (Practice.isOpen() ? Practice.finish().then(Places.back) : Places.back()));

  // The background measures its words, so every font has to be there first
  Promise.allSettled([...document.fonts].map((font) => font.load())).then(async () => {
    Background.start();
    Edges.draw();
    use(await Bridge.call("get_settings").catch(() => ({})));
    await Home.refresh().catch(() => {});   // the window must open even if the songs fail to load
    Places.warmUp();
  });

  return { toast, say, use, settings: () => settings, letterKeys };
})();
