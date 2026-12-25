// =====================================================================
// background.js: the diagonal "barber pole" field and the header tagline.
//
// The numbers below were approved (the launch on Dec 20, the rest on Dec 25).
// Change them only on purpose. Which way the pole shifts is in look.js.
//   Background.setActivity({ prepping: true })   a little faster (no green)
//   Background.launch()                       the green zoom when opening something
//   Background.release()                      back to normal size (when going back)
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
  // zoomed 1.12x, plus a margin). Fewer rows and shorter rows = less lag.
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
  const DRIFT_BASE = 40;                          // field lines px per second at 1x
  const BOOSTS = { prepping: 0.8, playing: 1.0, idle: 0.5 };
  const activity = { prepping: false, playing: false };

  function targetSpeed() {
    if (activity.prepping) return BOOSTS.prepping;
    if (activity.playing) return BOOSTS.playing;
    return BOOSTS.idle;
  }

  // ---------------- The launch zoom (approved Dec 20) ----------------
  const LAUNCH_RISE = 0.9;        // s to climb to the peak
  const LAUNCH_HOLD = 0.5;        // s at the peak
  const LAUNCH_PEAK = 16;         // top speed, times normal
  const HEADER_FALL = 2.2;        // s for the header to coast back down
  const FIELD_FALL = 0.7;         // s for the background to brake (harder than the header)
  const TEXT_BOOST = 4.5;         // background characters get this much extra push
  const GREEN_OFF_ABOVE = 1.2;    // green fades once speed is within this much of normal

  let launchStart = null;
  let launchFrom = BOOSTS.idle;

  const easeIn = (x) => x * x * x;                  // slow start, then rushes
  const easeOut = (x) => 1 - Math.pow(1 - x, 5);    // hard brake, then a short coast

  // Speed at time `now` on the launch curve, or null when the launch is over
  function launchSpeed(now, fall) {
    const t = (now - launchStart) / 1000;
    if (t < LAUNCH_RISE) return launchFrom + (LAUNCH_PEAK - launchFrom) * easeIn(t / LAUNCH_RISE);
    if (t < LAUNCH_RISE + LAUNCH_HOLD) return LAUNCH_PEAK;
    const f = (t - LAUNCH_RISE - LAUNCH_HOLD) / fall;
    if (f < 1) return LAUNCH_PEAK + (targetSpeed() - LAUNCH_PEAK) * easeOut(f);
    return null;
  }

  function launch() {
    if (launchStart !== null) return;
    launchStart = performance.now();
    launchFrom = speed;
    field.classList.add("launch");
    field.classList.add("zoom-hold");   // the pole stays zoomed in until release()
    tagline.classList.add("launch");
  }

  // Going back to the songs: the pole settles back to normal size
  function release() { field.classList.remove("zoom-hold"); }

  function endGlow() {
    field.classList.remove("launch");
    tagline.classList.remove("launch");
  }

  // Only the look of a launch, without its motion (used by the startup rehearsal)
  function showLaunchColours(on) {
    field.classList.toggle("launch", on);
    tagline.classList.toggle("launch", on);
  }

  // Aim the field's zoom at a point on screen (the thing that was clicked)
  function aimAt(x, y) { drift.style.transformOrigin = `${x}px ${y}px`; }

  // ---------------- Animation loop ----------------
  let speed = BOOSTS.idle;        // header and characters
  let driftSpeed = BOOSTS.idle;   // the lines' own speed: drops to 0 during a launch
  let textOffset = 0;
  let driftOffset = 0;
  let last = performance.now();

  function tick(now) {
    const dt = reduceMotion.matches ? 0 : Math.min(0.05, (now - last) / 1000);
    last = now;
    const target = targetSpeed();
    const launching = launchStart !== null ? launchSpeed(now, HEADER_FALL) : null;

    if (launching !== null) {
      speed = launching;
      const pastPeak = (now - launchStart) / 1000 > LAUNCH_RISE + LAUNCH_HOLD;
      if (pastPeak && speed < target + GREEN_OFF_ABOVE) endGlow();
    } else {
      if (launchStart !== null) endGlow();
      launchStart = null;
      speed += (target - speed) * Math.min(1, dt * 4);   // ease toward the target
    }

    // Header tagline
    // (tagHalf is measured once; reading scrollWidth every frame forced extra layout work)
    headerOffset = (headerOffset + headerBase() * speed * dt) % tagHalf;
    track.style.transform = `translateX(${-headerOffset}px)`;

    // Lines shift sideways; during a launch they stop
    driftSpeed += ((launching !== null ? 0 : speed) - driftSpeed) * Math.min(1, dt * 8);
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

    // Characters scroll down the diagonal; during a launch they brake faster and get a push
    let textSpeed = speed;
    if (launching !== null) {
      const fieldCurve = launchSpeed(now, FIELD_FALL);
      textSpeed = fieldCurve !== null ? target + (fieldCurve - target) * TEXT_BOOST : target;
    }
    textOffset += TEXT_BASE * textSpeed * dt;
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
    release,
    showLaunchColours,
    aimAt,
    setActivity: (a) => Object.assign(activity, a),
    setBpm: (value) => { bpm = value; },
    reduceMotion,
  };
})();
