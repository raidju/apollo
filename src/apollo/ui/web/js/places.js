// =====================================================================
// places.js: opening something and going back.
//
//   Places.open(sourceElement, { kicker, title, hue, render })
//   Places.back()
//
// Opening plays the green launch zoom: the Shelf flies toward the thing
// you clicked, and that thing grows to fill the window.
// Going back shrinks the screen into where it came from, with no green.
// =====================================================================

const Places = (() => {
  const opened = document.getElementById("opened");
  const inner = document.getElementById("openedInner");
  const shelf = document.getElementById("shelf");
  const ZOOM_AT = 450;     // ms after the click: zoom starts while the speed is still climbing
  const ZOOM_MS = 650;
  const EASE = "cubic-bezier(0.7, 0, 0.2, 1)";   // slow start, fast middle, soft landing
  let cameFrom = null;     // the clicked item's box, so Back can shrink into it

  const boxOf = (el) => {
    const r = el.getBoundingClientRect();
    return { left: r.left, top: r.top, width: r.width, height: r.height };
  };

  // The opened screen covers the frosted body area
  const fullBox = () => boxOf(document.getElementById("body"));

  const px = (b) => ({ left: b.left + "px", top: b.top + "px", width: b.width + "px", height: b.height + "px" });

  // Animate between two boxes with transform only (a "FLIP"): the screen is laid
  // out once at its final size and then scaled, which is far cheaper than
  // resizing it every frame. Its contents stay hidden until it lands.
  function grow(from, to, done, ms = ZOOM_MS) {
    opened.classList.add("show");
    Object.assign(opened.style, px(to));
    const asTransform = (b) =>
      `translate(${b.left - to.left}px, ${b.top - to.top}px) scale(${b.width / to.width}, ${b.height / to.height})`;
    opened.style.transformOrigin = "0 0";
    const anim = opened.animate([{ transform: asTransform(from) }, { transform: asTransform(to) }], {
      duration: Background.reduceMotion.matches ? 1 : ms,
      easing: EASE,
    });
    anim.onfinish = done;
  }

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

  function isOpen() { return opened.classList.contains("show"); }

  // The first zoom after the app starts used to freeze for about 0.3 s, because the
  // graphics card had never drawn those screens before. So play one short zoom at
  // startup, under a cover, and the first real one is as smooth as the rest.
  const REHEARSAL_MS = 300;
  const SHELF_RETURN_MS = 700;   // the Shelf needs 650 ms to settle back (see shelf.css)

  async function rehearse(sourceEl, render) {
    const cover = document.getElementById("startCover");
    const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
    if (!Background.reduceMotion.matches) {
      const full = fullBox();
      fillScreen("Workbench", "Apollo", render);
      document.body.classList.add("launching", "zoomed");
      Background.showLaunchColours(true);
      await new Promise((done) => grow(boxOf(sourceEl), full, done, REHEARSAL_MS));
      opened.classList.add("settled");
      await wait(REHEARSAL_MS);
      Background.showLaunchColours(false);
      opened.classList.remove("settled", "show");
      document.body.classList.remove("launching", "zoomed");
      await wait(SHELF_RETURN_MS);
    }
    cover.classList.add("gone");
    cover.addEventListener("transitionend", () => cover.remove(), { once: true });
  }

  function open(sourceEl, { kicker, title, hue = 230, render }) {
    if (isOpen()) return;
    const from = boxOf(sourceEl);
    const cx = from.left + from.width / 2;
    const cy = from.top + from.height / 2;

    // Aim the zoom at what was clicked
    const s = boxOf(shelf);
    shelf.style.transformOrigin = `${cx - s.left}px ${cy - s.top}px`;
    Background.aimAt(cx, cy);
    Background.launch();
    document.body.classList.add("launching");   // frosting off for the launch (see shelf.css)

    const back = fillScreen(kicker, title, render);

    opened.style.setProperty("--hue", hue);
    cameFrom = from;
    setTimeout(() => {
      document.body.classList.add("zoomed");
      grow(from, fullBox(), () => {
        document.body.classList.remove("launching");
        opened.classList.add("settled");
        back.focus();
      });
    }, Background.reduceMotion.matches ? 0 : ZOOM_AT);
  }

  function back() {
    if (!isOpen() || !cameFrom) return;   // no song opened yet, only the rehearsal
    opened.classList.remove("settled");
    document.body.classList.remove("zoomed");
    Background.release();
    grow(fullBox(), cameFrom, () => opened.classList.remove("show"));
  }

  return { open, back, isOpen, rehearse };
})();
