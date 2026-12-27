// =====================================================================
// background.js: the diagonal "barber pole" field and the header tagline.
//
// The numbers below were approved on Dec 25. Change them only on purpose.
// Which way the pole shifts is in look.js.
//   Background.setActivity({ prepping: true })   a little faster
//   Background.launch(seconds)                   rush behind a launch (js/launch.js)
//   Background.settle()                          the launch is over
//   Background.holdStill(true)                   stop moving, from the settings
// =====================================================================

const Background = (() => {
  const field = document.getElementById("field");
  const drift = document.getElementById("drift");
  const rotor = document.getElementById("rotor");
  const tagline = document.getElementById("tagline");
  const track = document.getElementById("tagTrack");
  const reduceMotion = matchMedia("(prefers-reduced-motion: reduce)");

  // ---------------- Header tagline ----------------
  const PHRASE = "自分の曲で練習する";   // "practice with your own songs"
  let headerOffset = 0;
  let tagHalf = 0;        // width of one loop of the tagline, measured once

  function buildTagline() {
    for (let i = 0; i < 24; i++) {   // enough for the widest screens
      const s = document.createElement("span");
      s.textContent = PHRASE + "  ·";
      track.appendChild(s);
    }
    tagHalf = track.scrollWidth / 2;
  }

  // ---------------- Diagonal field ----------------
  const ANGLE = 35;            // degrees: how steep the lines are
  const ROW_H = 46;            // px from one line to the next
  // Build only as much pole as the biggest window can show (the whole screen,
  // plus a margin). Fewer rows and shorter rows = less lag.
  const rad = (ANGLE * Math.PI) / 180;
  const screenW = Math.max(screen.width, window.innerWidth);
  const screenH = Math.max(screen.height, window.innerHeight);
  const ROTOR_W = Math.ceil((screenW * Math.cos(rad) + screenH * Math.sin(rad)) * 1.15 + 100);
  const ROW_COUNT = Math.ceil(((screenW * Math.sin(rad) + screenH * Math.cos(rad)) * 1.15) / ROW_H) + 4;
  const ROW_PHASE = 137;       // each row starts at a different point so they do not line up
  const ROW_PHRASES = [
    ["自分の曲で練習する", "アポロ"],
    ["APOLLO", "YOUR SONGS", "YOUR LESSONS"],
    ["ギター", "音楽", "あなたの歌"],
    ["E A D G B E", "練習"],
    ["アポロ", "APOLLO", "自分の曲"],
  ];
  const ACCENTS = ["", "accent-m", "", "accent-b", ""];
  const rows = [];

  const wrap = (i, n) => ((i % n) + n) % n;

  // The rows repeat after this many, so the lines can shift that far and start over.
  // Nothing is ever added, removed or drawn again, which would make the window stutter.
  const REPEAT = ROW_PHRASES.length;
  const REPEAT_H = REPEAT * ROW_H;

  // These are not spans on purpose: a style for the spans in a screen would make the browser
  // go through every word here too when that screen opens.
  function addWords(track, words) {
    words.forEach((w) => {
      const word = document.createElement("div");
      word.textContent = w;
      const dot = document.createElement("div");
      dot.className = "dot";
      dot.textContent = "・";
      track.append(word, dot);
    });
  }

  function addRow(index) {
    const accent = ACCENTS[wrap(index, REPEAT)];
    const el = document.createElement("div");
    el.className = "diag-row" + (accent ? " " + accent : "");
    const track = document.createElement("div");
    track.className = "diag-track";
    el.append(track);
    rotor.append(el);
    // Measure one set of words, then repeat it enough to fill the row with one set to
    // spare. The row slides by one set and starts over, which can't be seen.
    const words = ROW_PHRASES[wrap(index, REPEAT)];
    addWords(track, words);
    const first = track.firstElementChild.getBoundingClientRect();
    const setWidth = track.lastElementChild.getBoundingClientRect().right - first.left;
    const sets = Math.ceil(ROTOR_W / setWidth) + 1;
    for (let i = 1; i < sets; i++) addWords(track, words);
    rows.push({ track, setWidth, index });
  }

  function buildField() {
    const height = ROW_COUNT * ROW_H;
    rotor.style.width = ROTOR_W + "px";
    rotor.style.marginLeft = -ROTOR_W / 2 + "px";
    // One more repeat above the top, to shift down into view
    rotor.style.marginTop = -height / 2 - REPEAT_H + "px";
    rotor.style.transformOrigin = `50% ${height / 2 + REPEAT_H}px`;
    for (let i = -REPEAT; i < ROW_COUNT; i++) addRow(i);
  }

  // ---------------- Speeds ----------------
  let bpm = 92;                                   // the open song's tempo (92 until songs report theirs)
  const headerBase = () => (bpm / 60) * 40;       // tagline px per second at 1x
  const TEXT_BASE = 70;                           // field characters px per second at 1x
  // field lines px per second at 1x. The words slide down as they go left. At this
  // speed, lines that shift left go up just as fast, so it all glides straight left.
  const DRIFT_BASE = TEXT_BASE * Math.tan(rad);
  const BOOSTS = { prepping: 0.8, playing: 1.0, idle: 0.5 };
  const activity = { prepping: false, playing: false };

  function targetSpeed() {
    if (activity.prepping) return BOOSTS.prepping;
    if (activity.playing) return BOOSTS.playing;
    return BOOSTS.idle;
  }

  // ---------------- The rush behind a launch ----------------
  const RUSH_RISE = 0.45;         // s to reach the top speed
  const RUSH_FALL = 0.8;          // s to settle down again
  const RUSH_PEAK = 36;           // top speed, times normal
  const GLOW_OFF = 0.6;           // the glow ends this far into the settling down

  let rush = null;                // { start, seconds } while it lasts

  // How many times faster than normal, or null when the rush is over
  function rushSpeed(now) {
    const t = (now - rush.start) / 1000;
    const falling = (t - rush.seconds) / RUSH_FALL;
    if (falling >= 1) return null;
    if (falling > GLOW_OFF) glow(false);
    if (falling > 0) return 1 + (RUSH_PEAK - 1) * (1 - falling) ** 3;
    return 1 + (RUSH_PEAK - 1) * Math.min(1, t / RUSH_RISE) ** 2;
  }

  function glow(on) {
    field.classList.toggle("launch", on);
    tagline.classList.toggle("launch", on);
  }

  function launch(seconds) {
    rush = { start: performance.now(), seconds };
    glow(true);
  }

  // The launch is over, maybe early: start settling down now
  function settle() {
    if (rush) rush.seconds = Math.min(rush.seconds, (performance.now() - rush.start) / 1000);
  }

  // ---------------- Holding still ----------------
  // A setting, for anyone the movement bothers. A launch still moves it.
  let isStill = false;

  function holdStill(on) {
    isStill = Boolean(on);
    field.classList.toggle("still", isStill);
  }

  // ---------------- Animation loop ----------------
  let speed = BOOSTS.idle;        // header and characters
  let driftSpeed = BOOSTS.idle;   // the lines' own speed: drops to 0 during a launch
  let textOffset = 0;
  let driftOffset = 0;
  let last = performance.now();

  function tick(now) {
    const dt = reduceMotion.matches || (isStill && !rush) ? 0 : Math.min(0.05, (now - last) / 1000);
    last = now;
    speed += (targetSpeed() - speed) * Math.min(1, dt * 4);   // ease toward the target
    let times = rush ? rushSpeed(now) : 1;
    if (times === null) {
      rush = null;
      times = 1;
    }

    // Header tagline
    // (tagHalf is measured once; reading scrollWidth every frame forced extra layout work)
    headerOffset = (headerOffset + headerBase() * speed * times * dt) % tagHalf;
    track.style.transform = `translateX(${-headerOffset}px)`;

    // Lines shift sideways; during a launch they stop
    driftSpeed += ((rush ? 0 : speed) - driftSpeed) * Math.min(1, dt * 8);
    driftOffset += Look.poleShift * DRIFT_BASE * driftSpeed * dt;
    rotor.style.transform = `rotate(${-ANGLE}deg) translateY(${wrap(driftOffset, REPEAT_H)}px)`;
    const startedOver = Math.floor(driftOffset / REPEAT_H) * REPEAT;

    // Characters scroll down the diagonal
    textOffset += TEXT_BASE * speed * times * dt;
    for (const { track: words, setWidth, index } of rows) {
      const phase = wrap(-textOffset + (index - startedOver) * ROW_PHASE, setWidth);
      words.style.transform = `translateX(${phase - setWidth}px)`;
    }

    requestAnimationFrame(tick);
  }

  function start() {
    buildTagline();
    buildField();
    last = performance.now();
    requestAnimationFrame(tick);
  }

  return {
    start,
    launch,
    settle,
    holdStill,
    setActivity: (a) => Object.assign(activity, a),
    setBpm: (value) => { bpm = value; },
    reduceMotion,
  };
})();
