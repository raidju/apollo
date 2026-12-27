// =====================================================================
// places.js: opening something and going back.
//
//   Places.show({ id, title, ... })   a screen slides in from the right,
//                                     and the song list stays where it is
//   Places.launch(source, look, onCovered)
//                                     the player's launch plays (js/launch.js)
//                                     and the practice stage takes the window
//   Places.back()                     close the screen that is open
//
// Keyboard: opening a screen moves the focus to its title, and closing it
// puts the focus back on the button that opened it.
// =====================================================================

const Places = (() => {
  const { make, button, kbd } = Dom;
  const panel = document.getElementById("panel");
  const glass = document.getElementById("panelEdge");
  const body = document.body;
  const cover = document.getElementById("startCover");

  let screen = null;           // what is open: the object given to show()
  let parts = null;            // its elements that can change
  let opener = null;           // the button that opened it

  const isOpen = (id) => screen !== null && (id === undefined || screen.id === id);

  // screen: {
  //   id          "song", "plan", "tuner"...
  //   title, note a line next to the title
  //   color       a song's color, or left out
  //   menu        id of the menu button that stays lit
  //   draw()      the contents: an element, or a list of them
  //   foot()      what to do here, along the bottom edge (left out: no foot)
  //   isSmall     a small panel on the right edge, instead of the whole space
  //   buttons     more buttons next to Close
  //   onSpace()   what Space does, onClose() what to stop
  // }
  function show(next) {
    const wasOpen = screen !== null;
    if (wasOpen) screen.onClose?.();
    else opener = document.activeElement !== body ? describe(document.activeElement) : null;
    screen = next;

    const title = make("h2", "panel-title");
    title.tabIndex = -1;       // the focus lands here, but Tab doesn't stop on it
    title.id = "panelTitle";
    const note = make("span", "panel-note");
    const close = button("btn-glass", ["Close ", kbd("Esc")], back);
    const inside = make("div", "panel-body");
    const foot = make("footer", "panel-foot");
    const buttons = make("div", "panel-buttons");
    parts = { title, note, inside, foot, buttons, close };
    const head = make("header", "panel-head", [title, note, buttons]);
    drawButtons();
    panel.replaceChildren(head, inside, foot);
    panel.dataset.screen = next.id;
    panel.classList.toggle("small", Boolean(next.isSmall));
    update();

    body.classList.add("open");
    panel.classList.remove("slides", "swaps");
    void panel.offsetWidth;    // so the animation starts again
    panel.classList.add(wasOpen ? "swaps" : "slides");
    Edges.draw();
    Home.scrollToChosen(false);
    markMenu();
    title.focus({ preventScroll: true });
  }

  function drawButtons() {
    parts.buttons.replaceChildren(...(screen.buttons || []), parts.close);
  }

  // Draw the open screen again, for example after a score or a song changed
  function update(changes = {}) {
    Object.assign(screen, changes);
    if (changes.buttons) drawButtons();
    parts.title.textContent = screen.title;
    parts.title.title = screen.title;
    parts.note.textContent = screen.note || "";
    panel.style.setProperty("--c", screen.color || "var(--ink)");
    // Only on the glass. On the body, every element on the page is worked out again.
    glass.style.setProperty("--panel-c", screen.color || "#6c8fdc");
    Dom.redraw(parts.inside, () => screen.draw());
    const foot = screen.foot?.();
    parts.foot.hidden = !foot;
    Dom.redraw(parts.foot, () => foot || []);
  }

  function back() {
    if (Launch.isPlaying()) return Launch.skip();
    if (!screen) return;
    const hadFocus = panel.contains(document.activeElement);
    hide();
    Home.refresh();
    if (hadFocus) find(opener)?.focus({ preventScroll: true });
  }

  function hide() {
    screen?.onClose?.();
    screen = null;
    body.classList.remove("open");
    Edges.draw();
    Home.scrollToChosen(false);
    markMenu();
  }

  // The home menu redraws its lists, so remember a button by its name and not the element
  function describe(element) {
    return { id: element.id, key: element.dataset.key };
  }

  function find(described) {
    if (!described) return null;
    if (described.id) return document.getElementById(described.id);
    return described.key ? document.querySelector(`#home [data-key="${CSS.escape(described.key)}"]`) : null;
  }

  function markMenu() {
    const lit = screen?.menu || "songsBtn";
    for (const b of document.querySelectorAll("#nav button")) {
      if (b.id === lit) b.setAttribute("aria-current", "page");
      else b.removeAttribute("aria-current");
    }
  }

  // Ends when the stage is fully uncovered
  async function launch(source, { title, color }, onCovered) {
    const from = source.getBoundingClientRect();
    hide();
    body.classList.add("away");              // the home menu fades out (see home.css)
    await Launch.play({ title, color, from, onCovered });
  }

  function leaveStage() {
    body.classList.remove("away");
  }

  const isAway = () => body.classList.contains("away");

  // A click during a launch skips to what it opens
  document.addEventListener("pointerdown", () => Launch.skip());

  // Get the launch ready while the start cover is still up, so the first one is smooth
  async function warmUp() {
    if (!Background.reduceMotion.matches) await Launch.warmUp();
    cover.classList.add("gone");
    cover.addEventListener("transitionend", () => cover.remove(), { once: true });
    setTimeout(() => cover.remove(), 600);   // with reduced motion there may be no transition
  }

  return {
    show, update, back, isOpen, launch, leaveStage, isAway, warmUp,
    pressSpace: () => screen?.onSpace?.(),
  };
})();
