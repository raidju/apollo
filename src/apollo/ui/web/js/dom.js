// =====================================================================
// dom.js: small helpers every screen uses to build its contents.
// Text always goes in with textContent, so a song title can never inject HTML.
//
// Everything that can be clicked is a real <button> or <input>, so Tab
// reaches it and screen readers can name it.
// =====================================================================

const Dom = (() => {
  const SAME_PRESS_MS = 600;   // longer than a double click takes, or a held key to repeat

  // make("p", "note", "Hello"), or make("div", "row", [child, "text", child])
  function make(tag, className = "", content = []) {
    const e = document.createElement(tag);
    if (className) e.className = className;
    e.append(...[content].flat().filter((item) => item !== null && item !== undefined));
    return e;
  }

  function button(className, content, onClick) {
    const b = make("button", className, content);
    b.type = "button";
    b.addEventListener("click", () => onClick(b));
    return b;
  }

  // For a button whose words don't say enough on their own, such as "Play" in a list.
  // Start with the words on the button, in the same order: someone who controls the
  // computer by voice says what they see. Words in separate elements need a " " between them.
  function named(button, name) {
    button.setAttribute("aria-label", name);
    return button;
  }

  // `key` finds the same button again after a redraw that moves it (see redraw)
  function keyed(element, key) {
    element.dataset.key = key;
    return element;
  }

  const kbd = (text) => make("kbd", "", text);

  // A setting that is on or off, with a line about what it does when its name isn't enough
  function toggle(name, isOn, onChange, about = "") {
    const flip = named(keyed(button("toggle", "", () => {
      const on = flip.getAttribute("aria-checked") !== "true";
      flip.setAttribute("aria-checked", on);
      onChange(on, flip);
    }), name), about ? `${name}. ${about}` : name);
    flip.setAttribute("role", "switch");
    flip.setAttribute("aria-checked", isOn);
    return make("div", "setting", [settingName(name, about), flip]);
  }

  function settingName(name, about = "") {
    return make("div", "setting-name", [make("b", "", name), about ? make("small", "", about) : null]);
  }

  // A few choices in one strip, where one is picked: [[value, "Name"], ...]
  function choices(label, options, picked, onPick) {
    const strip = make("div", "choices");
    strip.setAttribute("role", "group");
    strip.setAttribute("aria-label", label);
    for (const [value, name] of options) {
      const b = keyed(button("", name, () => {
        for (const other of strip.children) other.setAttribute("aria-pressed", other === b);
        onPick(value);
      }), `${label}: ${value}`);
      b.setAttribute("aria-pressed", value === picked);
      strip.append(b);
    }
    return strip;
  }

  // For things that can't be undone: the first press asks, the second one does it.
  // A double click or a held key is still the first press.
  function confirmed(className, name, question, onYes) {
    let pressedAt = -SAME_PRESS_MS;
    const b = button(className, name, () => {
      const isSamePress = performance.now() - pressedAt < SAME_PRESS_MS;
      pressedAt = performance.now();
      if (isSamePress) return;
      if (b.dataset.asked) return onYes(b);
      b.dataset.asked = "yes";
      b.textContent = question;
    });
    b.dataset.keepsFocus = "yes";
    b.setAttribute("aria-live", "polite");
    b.addEventListener("blur", () => {
      delete b.dataset.asked;
      b.textContent = name;
    });
    return b;
  }

  const FOCUSABLE = "button:not(:disabled), input:not(:disabled)";

  // Fill `box` again with `draw`, and keep the keyboard focus where it was: on the button
  // with the same key, or else on the one that took its place.
  function redraw(box, draw) {
    const focused = box.contains(document.activeElement) ? document.activeElement : null;
    const at = focused ? [...box.querySelectorAll(FOCUSABLE)].indexOf(focused) : -1;
    const key = focused?.dataset.key;
    box.replaceChildren(...[draw()].flat().filter(Boolean));
    if (!focused) return;
    const now = [...box.querySelectorAll(FOCUSABLE)];
    const same = key && now.find((e) => e.dataset.key === key);
    (same || now[Math.min(Math.max(at, 0), now.length - 1)])?.focus({ preventScroll: true });
  }

  return { make, button, named, keyed, kbd, toggle, settingName, choices, confirmed, redraw };
})();
