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
  let rowShift = 0;            // how many whole rows the lines have shifted (negative: left)

  const wrap = (i, n) => ((i % n) + n) % n;

  // Each row's text must cover the full width of the rotor
  const MIN_HALF = ROTOR_W;

  function addWords(track, words) {
    words.forEach((w) => {
      const word = document.createElement("span");
      word.textContent = w;
      const dot = document.createElement("span");
      dot.className = "dot";
      dot.textContent = "・";
      track.append(word, dot);
    });
  }

  function fillRow(row, contentIndex) {
    const words = ROW_PHRASES[wrap(contentIndex, ROW_PHRASES.length)];
    const accent = ACCENTS[wrap(contentIndex, ACCENTS.length)];
    row.el.className = "diag-row" + (accent ? " " + accent : "");
    row.contentIndex = contentIndex;
    row.track.replaceChildren();
    // Measure one set of words, then repeat just enough of them. Two identical
    // halves make the loop seamless; keeping it short keeps the page fast.
    addWords(row.track, words);
    const last = row.track.lastElementChild;
    const setWidth = last.offsetLeft + last.offsetWidth - row.track.firstElementChild.offsetLeft;
    const sets = Math.ceil(MIN_HALF / setWidth);
    for (let i = 1; i < sets * 2; i++) addWords(row.track, words);
    row.half = setWidth * sets;
  }

  function buildField() {
    rotor.style.width = ROTOR_W + "px";
    rotor.style.height = ROW_COUNT * ROW_H + "px";
    rotor.style.marginLeft = -ROTOR_W / 2 + "px";
    rotor.style.marginTop = (-ROW_COUNT * ROW_H) / 2 + "px";
    for (let i = 0; i < ROW_COUNT; i++) {
      const el = document.createElement("div");
      const t = document.createElement("div");
      t.className = "diag-track";
      el.appendChild(t);
      rotor.appendChild(el);
      const row = { el, track: t, half: 0, contentIndex: i };
      rows.push(row);
      fillRow(row, i);
    }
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
    while (rowShift < Math.floor(driftOffset / ROW_H)) {
      // A whole row has passed: move the bottom row to the top with new words
      rowShift++;
      const recycled = rows.pop();
      fillRow(recycled, rows[0].contentIndex - 1);
      rotor.insertBefore(recycled.el, rotor.firstChild);
      rows.unshift(recycled);
    }
    while (rowShift > Math.floor(driftOffset / ROW_H)) {
      // The same, the other way: the top row goes to the bottom
      rowShift--;
      const recycled = rows.shift();
      fillRow(recycled, rows[rows.length - 1].contentIndex + 1);
      rotor.appendChild(recycled.el);
      rows.push(recycled);
    }
    rotor.style.transform = `rotate(${-ANGLE}deg) translateY(${wrap(driftOffset, ROW_H)}px)`;

    // Characters scroll down the diagonal
    textOffset += TEXT_BASE * speed * times * dt;
    rows.forEach((row) => {
      // contentIndex goes negative as rows recycle, so wrap the phase to stay in 0..half
      const phase = wrap(-textOffset + row.contentIndex * ROW_PHASE, row.half);
      row.track.style.transform = `translateX(${phase - row.half}px)`;
    });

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
