// =====================================================================
// appearance.js: picking the launch, and turning movement off.
// The first three launches are open to everyone and show a small preview.
// Achievements unlock the others (achievements.py). Those have a button that
// plays them once over the whole window, also while they are locked.
// =====================================================================

const Appearance = (() => {
  const { make, button, named, keyed, toggle } = Dom;

  const OPEN_TO_ALL = 3;
  const PREVIEW_W = 330;
  const PREVIEW_H = 138;        // the shape of the box it is shown in, so the name is never cut off
  const LOOP_S = 1.6;          // how long a preview rests on the finished launch before it plays again
  const STILL_AT = 0.86;       // the moment a still preview shows, as a share of the launch

  let launches = [];           // from list_achievements()
  let achievements = [];
  let settings = {};
  let previews = [];           // draw(t) for each preview
  let startedAt = 0;
  let looping = 0;

  // A launch's name, before the list has loaded too
  const nameOf = (id) => launches.find((l) => l.id === id)?.name || id.charAt(0).toUpperCase() + id.slice(1);

  async function open() {
    settings = App.settings();
    Places.show({
      id: "look", title: "Appearance", menu: "settingsBtn", draw, onClose: stop,
      buttons: [button("btn-glass", "Back to Settings", SettingsScreen.open)],
    });
    await load();
    if (Places.isOpen("look")) Places.update();
  }

  async function load() {
    const answer = await Bridge.call("list_achievements").catch((err) => ({ error: err.message }));
    if (answer.error) return App.toast(answer.error, true);
    launches = answer.launches;
    achievements = answer.achievements;
  }

  function draw() {
    stop();
    if (!launches.length) return make("p", "quiet", "");
    const extras = launches.slice(OPEN_TO_ALL);
    const have = extras.filter((l) => l.unlocked).length;
    queueMicrotask(play);
    return [
      make("h3", "", "Launch animation"),
      group("launch-previews", launches.slice(0, OPEN_TO_ALL).map(preview)),
      make("div", "side-by-side", [
        make("h3", "", `More launches, ${have} of ${extras.length} unlocked`), button("btn-glass small", "See achievements", Achievements.open),
      ]),
      group("launch-extras", extras.map(extra)),
      make("div", "three-columns push-down", [
        toggle("Different launch each time", Launch.takesTurns(), (on) => change(() => Launch.takeTurns(on))),
        toggle("Turn off launches", Launch.isSkipped(), (on) => change(() => Launch.skipAll(on))),
        toggle("Turn off background motion", Boolean(settings.still_background), (on) => change(() => Bridge.call("save_settings", { still_background: on }))),
      ]),
    ];
  }

  function group(className, buttons) {
    const box = make("div", className, buttons);
    box.setAttribute("role", "group");
    box.setAttribute("aria-label", className === "launch-extras" ? "More launches" : "Launches");
    return box;
  }

  function pickButton(className, launch, content) {
    const b = keyed(button(className, content, () => change(() => Launch.choose(launch.id))), launch.id);
    b.setAttribute("aria-pressed", launch.id === settings.launch);
    return b;
  }

  const songToShow = () => Home.chosen() || { title: "Your song", hue: 10 };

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
      const { name: title, how } = achievements.find((a) => a.launch === launch.id);
      const caption = make("div", "launch-caption", [make("b", "", launch.name), make("span", "", `${title}: ${how}`)]);
      Launch.preview(launch.id, { caption, title: song.title, color: Words.colorOf(song), from: b.parentElement.getBoundingClientRect() });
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
