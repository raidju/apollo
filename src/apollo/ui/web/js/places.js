// =====================================================================
// places.js: opening something and going back.
//
//   Places.open(sourceElement, { kicker, title, color, render, launch })
//   Places.back()
//
// With launch: true, the player's launch plays first (js/launch.js).
// Without it, the screen just slides in.
// =====================================================================

const Places = (() => {
  const opened = document.getElementById("opened");
  const inner = document.getElementById("openedInner");
  const cover = document.getElementById("startCover");

  // Put the title, the contents and the Back button on the opened screen
  function fillScreen(kicker, title, render) {
    inner.replaceChildren();
    const k = document.createElement("span");
    k.className = "kicker";
    k.textContent = kicker;
    const h = document.createElement("h2");
    h.textContent = title;
    inner.append(k, h);
    if (render) render(inner);
    const back = document.createElement("button");
    back.className = "btn";
    back.innerHTML = "← Back to your songs <kbd>Esc</kbd>";
    back.addEventListener("click", Places.back);
    inner.append(back);
    return back;
  }

  const isOpen = () => document.body.classList.contains("away");

  async function open(sourceEl, { kicker, title, color, render, launch = false }) {
    if (isOpen()) return;
    const from = sourceEl.getBoundingClientRect();
    const back = fillScreen(kicker, title, render);
    opened.style.setProperty("--c", color);
    opened.classList.toggle("slides", !launch);
    document.body.classList.add("away");     // the home menu fades out (see home.css)
    const show = () => {
      opened.classList.add("show");
      back.focus({ preventScroll: true });
    };
    if (launch) await Launch.play({ title, color, from, onCovered: show });
    else show();
  }

  function back() {
    if (Launch.isPlaying()) return Launch.skip();
    if (!isOpen()) return;
    opened.classList.remove("show");
    document.body.classList.remove("away");
  }

  // A click during a launch skips to the opened screen
  document.addEventListener("pointerdown", () => Launch.skip());

  // Get the launch ready while the start cover is still up, so the first one is smooth
  async function warmUp() {
    if (!Background.reduceMotion.matches) await Launch.warmUp();
    cover.classList.add("gone");
    cover.addEventListener("transitionend", () => cover.remove(), { once: true });
  }

  return { open, back, isOpen, warmUp };
})();
