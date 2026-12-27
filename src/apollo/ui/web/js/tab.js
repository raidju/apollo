// =====================================================================
// tab.js: the guitar tab that scrolls past the line while you play.
//
//   Tab.open(chart, { start_s, end_s }, onDrag)
//   Tab.draw({ time_s, grades, next, pieces })     once for every frame
//
// It is one canvas, because a whole song has too many notes for elements.
// Drag over it to pick a few seconds: onDrag(from_s, to_s, time_s). The tab holds still
// while you drag, and moves along when you get to an edge.
// =====================================================================

const Tab = (() => {
  const canvas = document.getElementById("tab");
  const pen = canvas.getContext("2d");

  // Sizes in units (see --u in tokens.css)
  const UNITS_PER_S = 260;     // how far apart two notes a second apart are
  const LINE_AT = 340;         // where the line is, from the left
  const LINE_GLOW = 40;        // how far its glow reaches to each side
  const NOTE_W = 54;
  const NOTE_W_MIN = 24;       // fast notes on one string get narrower boxes
  const NOTE_H = 44;
  const TOP = 0.24;            // the strings fill this share of the height
  const BOTTOM = 0.9;
  const NOTE_FILL = "#2b2551";
  const NOTE_EDGE = "#9a90cf"; // 3 to 1 against the background, so a box can be told apart (WCAG 1.4.11)
  const HOLD_MIN = 24;         // a note that rings shorter than this past its box gets no tail
  const DRAG_MIN = 8;          // a shorter drag is only a click
  const EDGE = 130;            // dragging this close to an edge moves the tab along
  const EDGE_SPEED = 4;        // in seconds of the song each second, right at the edge

  // How a grade looks. Each one has its own outline too, not only its own color.
  const LOOKS = {
    perfect: { color: "--ok", fill: true }, good: { color: "--ok", fill: true },
    early: { color: "--warn", width: 4 }, late: { color: "--warn", width: 4 },
    wrong_pitch: { color: "--miss", dashed: true }, miss: { color: "--miss", dashed: true },
  };
  const NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];

  let notes = [];
  let strings = 6;
  let names = [];              // of the open strings, lowest first
  let section = { start_s: 0, end_s: 0 };
  let unit = 1;
  let time = 0;
  let drag = null;             // { from_s, to_s, x, moved, time_s, at, isDone }
  let dragged = () => {};
  let started = () => {};
  const colors = {};
  const line = document.createElement("canvas");   // the glowing line, drawn once

  function open(chart, part, { onDragStart, onDrag }) {
    strings = chart.tuning.length;
    names = chart.tuning.map((midi) => NAMES[midi % 12]);
    section = part;
    started = onDragStart;
    dragged = onDrag;
    drag = null;
    notes = chart.notes.filter((n) => n.start_s >= part.start_s - 8 && n.start_s < part.end_s + 8)
      .map((n) => ({ ...n, width: NOTE_W, room: Infinity }));
    // A box never covers the next one on its string
    const last = {};
    for (const note of notes) {
      const before = last[note.string];
      if (before) {
        const gap = (note.start_s - before.start_s) * UNITS_PER_S - 4;
        const fits = Math.max(NOTE_W_MIN, Math.min(NOTE_W, gap));
        before.width = Math.min(before.width, fits);
        note.width = fits;
        before.room = gap - NOTE_W / 2 - 4;
      }
      last[note.string] = note;
    }
    const style = getComputedStyle(document.documentElement);
    for (const name of ["--ground", "--ink", "--ok", "--warn", "--miss", "--rush"]) {
      colors[name] = style.getPropertyValue(name).trim();
    }
    resize();
  }

  function resize() {
    const box = canvas.getBoundingClientRect();
    if (!box.width) return;
    canvas.width = box.width * devicePixelRatio;
    canvas.height = box.height * devicePixelRatio;
    unit = document.querySelector(".unit").getBoundingClientRect().width / 100;
    drawLine();
  }

  // Blurring the glow again for every frame would be slow
  function drawLine() {
    const scale = devicePixelRatio * unit;
    line.width = 2 * LINE_GLOW * scale;
    line.height = canvas.height;
    const p = line.getContext("2d");
    p.shadowColor = p.fillStyle = colors["--rush"];
    p.shadowBlur = 18 * unit;
    // Drawn taller than the picture, so the glow doesn't fade at its ends
    p.fillRect((LINE_GLOW - 2) * scale, -line.height, 4 * scale, 3 * line.height);
  }

  const xOf = (time_s) => LINE_AT + (time_s - time) * UNITS_PER_S;
  const timeAt = (x) => time + (x - LINE_AT) / UNITS_PER_S;

  function draw({ time_s, grades, next, pieces }) {
    time = drag?.moved ? drag.time_s : time_s;
    pen.setTransform(devicePixelRatio * unit, 0, 0, devicePixelRatio * unit, 0, 0);
    const width = canvas.width / devicePixelRatio / unit;
    const height = canvas.height / devicePixelRatio / unit;
    pen.clearRect(0, 0, width, height);
    if (drag?.moved && !drag.isDone) moveAlong(width);
    const top = height * TOP;
    const apart = (height * (BOTTOM - TOP)) / (strings - 1);
    const yOf = (string) => top + (strings - 1 - string) * apart;   // the lowest string is at the bottom

    // Outside the part being practiced it is darker
    pen.fillStyle = "rgba(5, 4, 14, 0.5)";
    pen.fillRect(0, 0, Math.max(0, xOf(section.start_s) - NOTE_W / 2 - 6), height);
    const end = xOf(section.end_s) - NOTE_W / 2;
    if (end < width) pen.fillRect(end, 0, width - end, height);

    // The low strings are thicker, like on the guitar
    pen.fillStyle = "#5b5390";
    for (let s = 0; s < strings; s++) {
      const thick = 1.2 + (2.6 * (strings - 1 - s)) / (strings - 1);
      pen.fillRect(0, yOf(s) - thick / 2, width, thick);
    }
    pen.fillStyle = "rgba(244, 236, 220, 0.25)";
    for (const piece of pieces) {
      const x = xOf(piece.start_s) - NOTE_W / 2 - 4;
      if (x > 0 && x < width) pen.fillRect(x, top - 24, 1, apart * (strings - 1) + 48);
    }

    const [from_s, to_s] = drag?.moved ? [drag.from_s, drag.to_s].sort((a, b) => a - b) : [0, 0];
    if (drag?.moved) {
      const [from, to] = [xOf(from_s), xOf(to_s)];
      pen.fillStyle = "rgba(244, 236, 220, 0.16)";
      pen.fillRect(from, 0, to - from, height);
      pen.fillStyle = colors["--ink"];
      pen.fillRect(from - 1, 0, 2, height);
      pen.fillRect(to - 1, 0, 2, height);
    }

    // The line, and then the notes over it
    pen.drawImage(line, LINE_AT - LINE_GLOW, 0, 2 * LINE_GLOW, height);

    pen.textAlign = "center";
    pen.textBaseline = "middle";
    for (const note of notes) drawTail(note, xOf(note.start_s), yOf(note.string), width, LOOKS[grades[note.id]]);
    for (const note of notes) {
      const x = xOf(note.start_s);
      if (x < -NOTE_W || x > width + NOTE_W) continue;
      drawNote(note, x, yOf(note.string), LOOKS[grades[note.id]], next.has(note.id) || (note.start_s >= from_s && note.start_s < to_s));
    }

    // The string names stay at the left edge, over the notes that have gone by
    const edge = pen.createLinearGradient(0, 0, 56, 0);
    edge.addColorStop(0.7, colors["--ground"]);
    edge.addColorStop(1, "transparent");
    pen.fillStyle = edge;
    pen.fillRect(0, top - 24, 56, apart * (strings - 1) + 48);
    pen.font = '700 18px "Space Mono", monospace';
    for (let s = 0; s < strings; s++) {
      pen.fillStyle = colors["--ink"];
      pen.fillText(names[s], 22, yOf(s) + 1);
    }
  }

  // How long a note rings, up to the next one on its string
  function drawTail(note, x, y, width, look) {
    const from = x + note.width / 2;
    const to = Math.min(x + (note.end_s - note.start_s) * UNITS_PER_S, x + note.room);
    if (to - from < HOLD_MIN || to < 0 || from > width) return;
    pen.globalAlpha = 0.45;
    pen.fillStyle = look ? colors[look.color] : NOTE_EDGE;
    pen.beginPath();
    pen.roundRect(from - 8, y - 6, to - from + 8, 12, 6);
    pen.fill();
    pen.globalAlpha = 1;
  }

  function drawNote(note, x, y, look, isNext) {
    const { width } = note;
    pen.globalAlpha = look?.dashed ? 0.8 : 1;
    pen.beginPath();
    pen.roundRect(x - width / 2, y - NOTE_H / 2, width, NOTE_H, 11);
    pen.fillStyle = look?.fill ? colors[look.color] : look ? colors["--ground"] : NOTE_FILL;
    pen.fill();
    pen.lineWidth = look?.width || (isNext ? 3 : 2);
    pen.strokeStyle = look ? colors[look.color] : isNext ? colors["--ink"] : NOTE_EDGE;
    pen.setLineDash(look?.dashed ? [6, 5] : []);
    pen.stroke();
    pen.setLineDash([]);
    pen.fillStyle = look?.fill ? colors["--ground"] : colors["--ink"];
    pen.font = `700 ${width < 36 ? 16 : 24}px "Space Mono", monospace`;
    pen.fillText(note.fret, x, y + 1);
    pen.globalAlpha = 1;
  }

  // ---------------- Dragging ----------------

  // Near an edge, the song goes on under the pointer, up to the end of the part
  function moveAlong(width) {
    const now = performance.now();
    const passed_s = Math.min(0.1, (now - drag.at) / 1000);
    drag.at = now;
    const into = Math.max(0, Math.min(EDGE, drag.x - (width - EDGE))) - Math.max(0, Math.min(EDGE, EDGE - drag.x));
    const first_s = Math.min(section.start_s - 1, drag.time_s);
    const last_s = Math.max(section.end_s - 1, drag.time_s);
    drag.time_s = Math.max(first_s, Math.min(last_s, drag.time_s + (into / EDGE) * EDGE_SPEED * passed_s));
    time = drag.time_s;
    drag.to_s = timeAt(drag.x);
  }

  const unitsAt = (e) => (e.clientX - canvas.getBoundingClientRect().left) / unit;

  canvas.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    const x = unitsAt(e);
    drag = { from_s: timeAt(x), to_s: timeAt(x), x, moved: false, time_s: time, at: 0, isDone: false };
    canvas.setPointerCapture(e.pointerId);
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!drag || drag.isDone) return;
    const x = unitsAt(e);
    if (!drag.moved && Math.abs(x - drag.x) < DRAG_MIN) return;
    if (!drag.moved) {
      Object.assign(drag, { moved: true, time_s: time, at: performance.now() });
      started();                           // the song stops
    }
    drag.x = x;
    drag.to_s = timeAt(x);
  });
  canvas.addEventListener("pointerup", () => {
    if (!drag?.moved || drag.isDone) return drag?.isDone || (drag = null);
    drag.isDone = true;                    // it stays on the tab until open() shows the loop
    if (!dragged(Math.min(drag.from_s, drag.to_s), Math.max(drag.from_s, drag.to_s), drag.time_s)) drag = null;
  });
  canvas.addEventListener("pointercancel", () => { if (!drag?.isDone) drag = null; });

  window.addEventListener("resize", resize);
  return { open, draw, resize };
})();
