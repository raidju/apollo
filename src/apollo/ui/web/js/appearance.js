// =====================================================================
// appearance.js: picking the home menu and the launch, and turning movement off.
// The first three launches are open to everyone and show a small preview.
// Achievements unlock the others (achievements.py). Those have a button that
// plays them once over the whole window, also while they are locked.
// =====================================================================

const Appearance = (() => {
  const { make, button, named, keyed, toggle } = Dom;

  const OPEN_TO_ALL = 3;
  const PREVIEW_W = 264;
  const PREVIEW_H = 150;        // the shape of the box it is shown in, so the name is never cut off
  const LOOP_S = 1.6;          // how long a preview rests on the finished launch before it plays again
  const STILL_AT = 0.86;       // the moment a still preview shows, as a share of the launch

  let launches = [];           // from list_achievements()
  let settings = {};
  let previews = [];           // draw(t) for each preview
  let startedAt = 0;
  let looping = 0;

  // A launch's name, before the list has loaded too
  const nameOf = (id) => launches.find((l) => l.id === id)?.name || id.charAt(0).toUpperCase() + id.slice(1);

  async function open() {
    settings = App.settings();
    Places.show({
      id: "look", title: "Appearance", menu: "settingsBtn", draw, foot, onClose: stop,
      buttons: [button("btn-glass", "Back to Settings", SettingsScreen.open)],
    });
    await load();
    if (Places.isOpen("look")) Places.update();
  }

  async function load() {
    const answer = await Bridge.call("list_achievements").catch((err) => ({ error: err.message }));
    if (answer.error) return App.toast(answer.error, true);
    launches = answer.launches;
  }

  function draw() {
    stop();
    if (!launches.length) return make("p", "quiet", "");
    const extras = launches.slice(OPEN_TO_ALL);
    const have = extras.filter((l) => l.unlocked).length;
    queueMicrotask(play);
    return [
      make("div", "looks", [
        make("section", "", [make("h3", "", "Home menu"), group("Home menu", "look-previews", [menuPreview(false), menuPreview(true)])]),
        make("section", "", [make("h3", "", "Launch animation"), group("Launches", "look-previews", launches.slice(0, OPEN_TO_ALL).map(preview))]),
      ]),
      make("div", "side-by-side", [
        make("h3", "", `More launches, ${have} of ${extras.length} unlocked`), button("btn-glass small", "See achievements", Achievements.open),
      ]),
      group("More launches", "launch-extras", extras.map(extra)),
    ];
  }

  function foot() {
    if (!launches.length) return null;
    return make("div", "three-columns wide", [
      toggle("Different launch each time", Launch.takesTurns(), (on) => change(() => Launch.takeTurns(on))),
      toggle("Turn off launches", Launch.isSkipped(), (on) => change(() => Launch.skipAll(on))),
      toggle("Turn off background motion", Boolean(settings.still_background), (on) => change(() => Bridge.call("save_settings", { still_background: on }))),
    ]);
  }

  function group(name, className, buttons) {
    const box = make("div", className, buttons);
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", name);
    return box;
  }

  function pickButton(className, launch, content) {
    const b = keyed(button(className, content, () => change(() => Launch.choose(launch.id))), launch.id);
    b.setAttribute("aria-pressed", launch.id === settings.launch);
    return b;
  }

  const songToShow = () => Home.chosen() || { title: "Your song", hue: 10 };

  // A small drawing of each home menu, in the chosen song's color
  const GLASS = 'fill="#16132f" stroke="#a9a2b4"';
  const MENUS = {
    middle: `<path d="M44 34H204L193 64H33Z" fill="var(--c)"/><path d="M56 44h84v11H56z" fill="#f4ecdc"/>
      <path d="M36 72h52v6H36zM33 85h64v6H33zM30 98h44v6H30z" fill="#a59fc4"/><path d="M0 110H200L212 98V42L224 30H280V160H0Z" ${GLASS}/>
      <path d="M8 118h24v42H8zM36 124h24v36H36zM64 134h24v26H64zM92 146h24v14H92z" fill="var(--c)"/>`,
    side: `<path d="M0 20H38L50 32V108L74 126H280V160H0Z" ${GLASS}/><path d="M280 38H234L222 50V126H280Z" ${GLASS}/>
      <path d="M4 40h42v9H4z" fill="var(--c)"/><path d="M8 56h30v5H8zM8 68h34v5H8zM8 80h26v5H8z" fill="#a59fc4"/>
      <path d="M8 136h58v12H8z" fill="#f4ecdc"/><path d="M104 134h16v18h-16zM124 134h16v18h-16zM144 134h16v18h-16zM164 134h16v18h-16z" fill="var(--c)"/>`,
  };

  function menuPreview(isSide) {
    const b = keyed(button("launch-preview", make("b", "", isSide ? "Song list" : "Big songs"),
      () => change(() => Bridge.call("save_settings", { songs_on_side: isSide }))), isSide ? "songs left" : "songs middle");
    b.insertAdjacentHTML("afterbegin", `<svg viewBox="0 0 280 160" preserveAspectRatio="none" aria-hidden="true">${MENUS[isSide ? "side" : "middle"]}</svg>`);
    b.style.setProperty("--c", Words.colorOf(songToShow()));
    b.setAttribute("aria-pressed", isSide === Boolean(settings.songs_on_side));
    return b;
  }

  function preview(launch) {
    const canvas = make("canvas");
    canvas.setAttribute("aria-hidden", "true");
    const song = songToShow();
    const box = { left: 0, top: 0, width: PREVIEW_W, height: PREVIEW_H, right: PREVIEW_W, bottom: PREVIEW_H };
    previews.push(Launch.drawOn(canvas, PREVIEW_W, PREVIEW_H, launch.id, song.title, Words.colorOf(song), box));
    return pickButton("launch-preview", launch, [canvas, make("b", "", launch.name)]);
  }

  function extra(launch) {
    const name = launch.unlocked
      ? pickButton("launch-name", launch, launch.name)
      : make("div", "launch-name", make("span", "", [launch.name, make("small", "", `Locked: ${launch.unlocked_by}`)]));
    const show = named(keyed(button("launch-play", make("i"), (b) => {
      const song = songToShow();
      Launch.preview(launch.id, { title: song.title, color: Words.colorOf(song), from: b.parentElement.getBoundingClientRect() });
    }), `preview ${launch.id}`), `Preview ${launch.name}`);
    return make("div", launch.unlocked ? "launch-extra" : "launch-extra locked", [name, show]);
  }

  async function change(save) {
    const saved = await save().catch((err) => ({ error: err.message }));
    if (saved?.error) App.toast(saved.error, true);
    else if (saved) App.use(settings = saved);
    if (Places.isOpen("look")) Places.update();
  }

  // ---------------- Moving previews ----------------
  // They stay still when the player holds the background still, or the computer asks for less movement.

  function play() {
    const isStill = settings.still_background || Background.reduceMotion.matches;
    if (isStill) return previews.forEach((show) => show(Launch.COVER_S * STILL_AT));
    startedAt ||= performance.now();
    const mine = ++looping;
    let drawn = null;          // the moment on screen now
    (function next(now) {
      if (mine !== looping || !previews.length) return;
      const at = ((now - startedAt) / 1000) % (Launch.COVER_S + LOOP_S);
      const t = Math.min(at, Launch.COVER_S * STILL_AT);
      if (t !== drawn) previews.forEach((show) => show(t));   // nothing changes while it rests
      drawn = t;
      requestAnimationFrame(next);
    })(performance.now());
  }

  function stop() {
    looping++;
    previews = [];
  }

  return { open, nameOf };
})();
