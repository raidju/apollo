// =====================================================================
// launch.js: what plays when you start a song. Everyone has three, all
// with the song's name on the slant of the background pole:
//   rows    the name repeats in rows that run both ways, then slide apart
//   slice   the name is cut up, locks back together, and the window splits
//   roll    the name rolls like a barber pole, then shoots off
// Achievements open 11 more, which are in launches-earned.js.
//
//   Launch.choose("slice")   use this one from now on, and save the choice
//   Launch.takeTurns(true)   a different one each time, and save the choice
//   Launch.skipAll(true)     no launch at all, and save the choice
//   await Launch.play({ title, color, from, onCovered })
//   Launch.preview("wave", { title, color, from, caption })   show one, without choosing it
//
// The player's choices are the settings "launch" and "launch_turns" (settings.py).
//
// A launch is a drawing of one moment. `t` is the seconds since the click.
// At COVER_S the whole window is covered, and onCovered() puts the opened
// screen underneath. Then `exit` goes from 0 to 1 and uncovers it.
// =====================================================================

const Launch = (() => {
  const COVER_S = 1.4;
  const EXIT_S = 0.56;
  const SLANT = (-35 * Math.PI) / 180;   // the same as the pole in background.js

  // Sizes are for a 1400 x 800 window, and scale with it
  const SCENE_W = 1400;
  const SCENE_H = 800;
  const NAME_SIZE = 230;
  const NAME_SIZE_MIN = 70;    // a name that would be smaller than this is cut short
  const NAME_WIDTH = 1180;
  const MARGIN = 30;           // room around a drawn name, for its outline
  const OUTLINE = 3.5;

  const INK = "#f4ecdc";
  const BLUE = "#5f70b8";
  const PANES = ["#110e26", "#191231"];   // the solid strips that cover the window

  let chosen = "rows";
  let turns = false;           // play a different one each time
  let unlocked = [chosen];     // the ones the player can pick, for taking turns
  let skipped = false;         // the player turned launches off
  let next = chosen;           // the one that plays next
  let playing = null;          // { skip } while a launch plays

  // ---------------- Timing ----------------

  // How far `t` is between two moments, from 0 to 1
  const between = (t, from, to) => Math.max(0, Math.min(1, (t - from) / (to - from)));
  const slowDown = (x) => 1 - (1 - x) ** 3;
  const slowBothEnds = (x) => (x < 0.5 ? 4 * x ** 3 : 1 - (2 - 2 * x) ** 3 / 2);
  const overshoot = (x) => 1 + 2.2 * (x - 1) ** 3 + 1.2 * (x - 1) ** 2;   // goes a little too far, then settles

  // ---------------- Drawing the name ----------------

  const setFont = (pen, size) => { pen.font = `400 ${size}px "Dela Gothic One", sans-serif`; };

  // The name at the biggest size that fits. Each look of it (a color, filled or
  // outlined) is drawn once and reused, which keeps the animation light.
  function makeName(title, scale) {
    const pen = document.createElement("canvas").getContext("2d");
    const sizeFor = (text) => {
      setFont(pen, 100);
      return Math.min(NAME_SIZE, (NAME_WIDTH / pen.measureText(text).width) * 100);
    };
    let text = title;
    for (let length = title.length; sizeFor(text) < NAME_SIZE_MIN; ) {
      length--;
      text = title.slice(0, length).trimEnd() + "…";
    }
    const size = sizeFor(text);
    setFont(pen, size);
    pen.textBaseline = "middle";
    const { width, actualBoundingBoxAscent, actualBoundingBoxDescent } = pen.measureText(text);
    // How far the letters and their outline reach above and below the middle. The picture
    // is no taller than that: see-through edges take as long to draw as the letters do.
    const above = Math.ceil(actualBoundingBoxAscent + OUTLINE);
    const below = Math.ceil(actualBoundingBoxDescent + OUTLINE);
    const looks = new Map();

    function look(color, outlined) {
      const key = color + outlined;
      if (!looks.has(key)) {
        const picture = document.createElement("canvas");
        picture.width = (width + 2 * MARGIN) * scale;
        picture.height = (above + below) * scale;
        const p = picture.getContext("2d");
        p.scale(scale, scale);
        setFont(p, size);
        p.textBaseline = "middle";
        if (outlined) {
          Object.assign(p, { strokeStyle: color, lineWidth: OUTLINE, lineJoin: "round" });
          p.strokeText(text, MARGIN, above);
        } else {
          p.fillStyle = color;
          p.fillText(text, MARGIN, above);
        }
        looks.set(key, picture);
      }
      return looks.get(key);
    }
    // Where each letter starts and ends, counted from the middle of the name
    const letters = [];
    for (let i = 0; i < text.length; i++) {
      if (text[i] === " ") continue;
      const edge = (length) => pen.measureText(text.slice(0, length)).width - width / 2;
      letters.push({ left: edge(i), right: edge(i + 1) });
    }
    return { size, width, above, height: above + below, letters, look };
  }

  // Draw the name with its middle at x, y. `squash` flattens it, for the roll.
  function drawName(scene, color, x, y, { alpha = 1, squash = 1, outlined = false } = {}) {
    if (alpha <= 0) return;
    const { pen, name } = scene;
    pen.save();
    pen.globalAlpha = alpha;
    pen.translate(x, y);
    pen.scale(1, squash);
    pen.drawImage(name.look(color, outlined), -name.width / 2 - MARGIN, -name.above, name.width + 2 * MARGIN, name.height);
    pen.restore();
  }

  function drawPane(scene, color, x, y, width, height, alpha) {
    if (alpha <= 0) return;
    scene.pen.globalAlpha = alpha;
    scene.pen.fillStyle = color;
    scene.pen.fillRect(x, y, width, height);
    scene.pen.globalAlpha = 1;
  }

  // ---------------- The start they share ----------------

  // The background darkens, and what you clicked bursts in the song's color
  function drawStart(scene, t, exit) {
    const { pen, color, from } = scene;
    if (exit) return;
    pen.fillStyle = `rgba(10, 8, 24, ${0.6 * between(t, 0, 0.35)})`;
    pen.fillRect(0, 0, scene.width, scene.height);
    const burst = between(t, 0, 0.18);
    if (burst < 1) {
      const grow = from.width * 0.12 * burst;
      pen.globalAlpha = 1 - burst;
      pen.fillStyle = color;
      pen.beginPath();
      pen.roundRect(from.left - grow, from.top - grow, from.width + 2 * grow, from.height + 2 * grow, 18);
      pen.fill();
      pen.globalAlpha = 1;
    }
  }

  // The name races up the slant and stops hard, with a shake. Gives back its x,
  // or null before it is on its way.
  function arrive(scene, t) {
    const travelled = between(t, 0.06, 0.42);
    if (!travelled) return null;
    const speed = 1 - travelled;
    const shaking = t > 0.38 && t < 0.58;
    const shake = shaking ? Math.sin((t - 0.38) * 95) * 18 * (1 - between(t, 0.38, 0.58)) : 0;
    const x = (1 - slowDown(travelled)) * -1900;
    for (let i = 5; i > 0 && speed > 0.02; i--) {
      drawName(scene, scene.color, x - i * 130 * speed, 0, { alpha: 0.13 * (6 - i) * speed });
    }
    return x + shake;
  }

  // Stripes sweep along the outlined name until it is solid
  function drawFilling(scene, filled, x) {
    if (filled <= 0) return;
    if (filled >= 1) return drawName(scene, INK, x, 0);
    const { pen, name, color } = scene;
    const lean = name.size;
    const edge = -name.width / 2 - lean * 0.6 + (name.width + lean * 1.8) * filled;
    const stripes = [
      [-name.width * 2, edge, INK],
      [edge, edge + lean * 0.2, color],
      [edge + lean * 0.27, edge + lean * 0.37, BLUE],
    ];
    for (const [left, right, stripeColor] of stripes) {
      pen.save();
      pen.translate(x, 0);
      pen.beginPath();
      pen.moveTo(left + lean * 0.5, -lean);
      pen.lineTo(right + lean * 0.5, -lean);
      pen.lineTo(right - lean * 0.5, lean);
      pen.lineTo(left - lean * 0.5, lean);
      pen.clip();
      drawName(scene, stripeColor, 0, 0);
      pen.restore();
    }
  }

  // ---------------- The three launches ----------------
  // Everything here is turned to the slant, with 0, 0 in the middle of the window.
  // scene.reach is how far the corners of the window are from there.

  const LAUNCHES = {
    rows(scene, t, exit) {
      const { name, color, reach } = scene;
      const rowHeight = name.size * 1.02;
      const spread = overshoot(between(t, 0.4, 0.66));      // the rows fan out from the middle
      const step = name.width + name.size * 0.55;           // from one copy of the name to the next
      const copies = Math.max(5, Math.ceil((2 * reach + name.width) / step) + 1);
      const loop = step * copies;
      const rowCount = Math.ceil((reach + rowHeight) / rowHeight);
      const long = reach + 1100;
      const wait = Math.min(0.035, 0.28 / rowCount);        // each row leaves a little after the one before
      const x = exit ? 0 : arrive(scene, t);

      for (let k = -rowCount; k <= rowCount; k++) {
        const far = Math.abs(k);
        const way = k % 2 ? -1 : 1;                         // every other row runs the other way
        const away = way * between(exit, far * wait, 0.72 + far * wait) ** 3 * (2 * long + 400);
        const y = k * rowHeight * (k ? spread : 1);
        drawPane(scene, PANES[far % 2], -long + away, y - rowHeight / 2 - 1, 2 * long, rowHeight + 2, between(t, 0.95, 1.3));
        if (!k || t <= 0.4) continue;

        const run = way * (t * 40 - (1 - slowDown(between(t, 0.4, 1.25))) * step * 2.4);
        const fade = 1 - between(exit, 0.6, 0.95);
        const lit = between(t, 0.62 + far * 0.1, 0.85 + far * 0.1);
        const rowColor = k % 2 ? color : BLUE;
        for (let j = 0; j < copies; j++) {
          const along = run + j * step + (k % 2 ? step / 2 : 0);
          const at = (((along % loop) + loop) % loop) - loop / 2 + away;
          if (Math.abs(at) > reach + name.width / 2) continue;
          drawName(scene, rowColor, at, y, { alpha: 0.75 * between(t, 0.4, 0.6) * fade, outlined: true });
          drawName(scene, rowColor, at, y, { alpha: 0.32 * lit * fade });
        }
      }

      if (x === null) return;
      const leaving = between(exit, 0, 0.72);
      const nameX = x + leaving ** 3 * 3300;
      drawName(scene, INK, nameX, 0, { outlined: true });
      drawFilling(scene, slowBothEnds(between(t, 0.46, 1.05)), nameX);
      for (let i = 1; i < 5 && exit; i++) {
        drawName(scene, color, nameX - i * 150 * leaving, 0, { alpha: 0.16 * (5 - i) * leaving });
      }
    },

    slice(scene, t, exit) {
      const { pen, name, color, reach } = scene;
      const PIECES = 5;
      const COLORS = [color, BLUE, INK, color, BLUE];
      const height = (name.size * 1.1) / PIECES;
      const top = -name.size * 0.55;
      const gap = slowBothEnds(exit) * (reach + 200);       // how far the two halves have split
      const slip = gap * 0.26;
      const wide = reach + 500;
      const x = exit ? 0 : arrive(scene, t);

      const covered = between(t, 1.0, 1.32);
      drawPane(scene, PANES[0], -wide - slip, -reach - 100 - gap, 2 * wide, reach + 100, covered);
      drawPane(scene, PANES[1], -wide + slip, gap, 2 * wide, reach + 100, covered);
      if (x === null) return;

      for (const half of [-1, 1]) {                         // above the cut, then below it
        for (let i = 0; i < PIECES; i++) {
          const y0 = half < 0 ? top + i * height : Math.max(top + i * height, 0);
          const y1 = half < 0 ? Math.min(top + (i + 1) * height, 0) : top + (i + 1) * height;
          if (y1 <= y0) continue;
          const opens = slowDown(between(t, 0.44 + i * 0.03, 0.62 + i * 0.03));
          const closes = overshoot(between(t, 0.84 + i * 0.035, 1.04 + i * 0.035));
          const open = opens * (1 - closes);
          const dx = (i % 2 ? 1 : -1) * (210 + i * 34) * (0.8 + between(t, 0.5, 1) * 0.6) * open;
          const dy = (i - 2) * height * 0.5 * open;
          const solid = between(t, 1.0 + i * 0.03, 1.1 + i * 0.03);
          pen.save();
          pen.translate(x + dx + half * slip, dy + half * gap);
          pen.beginPath();
          pen.rect(-wide - 200, y0 - 0.4, 2 * wide + 400, y1 - y0 + 0.8);
          pen.clip();
          for (let echo = 1; echo < 4 && open > 0.03; echo++) {
            drawName(scene, COLORS[i], -dx * 0.16 * echo, 0, { alpha: 0.16 * (4 - echo) });
          }
          if (t < 0.44) {
            drawName(scene, INK, 0, 0, { outlined: true });
          } else {
            drawName(scene, COLORS[i], 0, 0, { alpha: 1 - solid });
            drawName(scene, INK, 0, 0, { alpha: solid });
          }
          pen.restore();
        }
      }

      // The cut itself: a bright line along the whole window
      const cut = slowDown(between(t, 1.16, 1.34));
      for (const half of [-1, 1]) {
        drawPane(scene, INK, -wide, half * gap - 2, 2 * wide * cut, 4, cut && 1 - exit);
      }
    },

    roll(scene, t, exit) {
      const { pen, color, reach } = scene;
      const COLORS = [INK, color, BLUE];
      const RADIUS = 430;                                   // of the barrel the names are on
      const APART = 0.5;                                    // the angle between two names
      const turns = (1 - slowDown(between(t, 0.05, 1.02))) * 21;   // names still to roll past
      const nearest = Math.round(turns);
      const blur = between(turns * APART, 0, 3);
      const appear = between(t, 0.05, 0.3);
      const wide = reach + 500;
      const x = exit ** 3 * (2 * wide + 400);

      drawPane(scene, PANES[0], -wide + x, -reach - 100, 2 * wide + 2000, 2 * reach + 200, between(t, 1.05, 1.35));

      for (let k = -3; k <= 3; k++) {
        const angle = (k - (turns - nearest)) * APART;
        const isMain = k === 0 && nearest === 0;
        if (Math.abs(angle) > 1.5 || isMain) continue;
        const squash = Math.cos(angle);
        const y = Math.sin(angle) * RADIUS;
        const nameColor = COLORS[(((k + nearest) % 3) + 3) % 3];
        const fade = (1 - between(t, 1.02, 1.3) * 0.55) * (1 - between(exit, 0.1, 0.5));
        // Dim while they race past. Brighter names flash more than 3 times a second, which
        // can cause a seizure (WCAG 2.3.1).
        const alpha = appear * squash ** 2 * fade * (1 - 0.78 * Math.min(1, blur * 5));
        drawName(scene, nameColor, x * 0.2, y, { alpha: alpha * 0.9, squash });
        for (const side of blur > 0.15 ? [-1, 1] : []) {
          drawName(scene, nameColor, x, y + side * 26 * blur, { alpha: alpha * 0.25 * blur, squash });
        }
      }
      if (nearest !== 0) return;

      if (!exit) {
        const click = 1 + 0.09 * Math.sin(between(t, 1.02, 1.16) * Math.PI);   // it clicks into place
        pen.save();
        pen.scale(click, click);
        drawName(scene, INK, 0, Math.sin(-turns * APART) * RADIUS, { alpha: appear, squash: Math.cos(turns * APART) });
        pen.restore();
        return;
      }
      const pullBack = Math.sin(between(exit, 0, 0.4) * Math.PI) * 60;
      for (let i = 6; i > 0; i--) {
        const tail = i * 200 * Math.min(1, exit ** 3 * 5);
        drawName(scene, color, x - tail, 0, { alpha: 0.06 * (7 - i) * Math.min(1, exit * 3) });   // faint and one color, so it doesn't flash
      }
      // It fades as it speeds up, because bright letters racing past flash too
      drawName(scene, INK, x - pullBack, 0, { alpha: 1 - 0.9 * between(exit, 0.3, 0.55) });
    },

    ...makeEarnedLaunches({
      INK, BLUE, PANES, MARGIN,
      between, slowDown, slowBothEnds, overshoot, drawName, drawPane,
    }),
  };

  // ---------------- Playing one ----------------

  // A canvas over the whole window, with one launch ready to draw on it
  function makeScene(launch, title, color, from) {
    const canvas = document.createElement("canvas");
    canvas.className = "launch-canvas";
    canvas.setAttribute("aria-hidden", "true");
    document.body.append(canvas);
    return { draw: drawOn(canvas, innerWidth, innerHeight, launch, title, color, from), canvas, remove: () => canvas.remove() };
  }

  // Get one launch ready on a canvas of this size. Gives back draw(t, exit).
  function drawOn(canvas, canvasWidth, canvasHeight, launch, title, color, from) {
    const scale = Math.min(canvasWidth / SCENE_W, canvasHeight / SCENE_H);
    const sharpness = Math.min(2 / scale, devicePixelRatio);   // more than this isn't visible, only slower
    canvas.width = canvasWidth * sharpness;
    canvas.height = canvasHeight * sharpness;

    const pen = canvas.getContext("2d");
    const width = canvasWidth / scale;
    const height = canvasHeight / scale;
    const scene = {
      pen, color, width, height,
      reach: Math.hypot(width, height) / 2,
      name: makeName(title, scale * sharpness),
      from: { left: from.left / scale, top: from.top / scale, width: from.width / scale, height: from.height / scale },
    };
    return (t, exit = 0) => {
      pen.setTransform(scale * sharpness, 0, 0, scale * sharpness, 0, 0);
      pen.clearRect(0, 0, width, height);
      drawStart(scene, t, exit);
      pen.translate(width / 2, height / 2);
      pen.rotate(SLANT);
      LAUNCHES[launch](scene, t, exit);
    };
  }

  // Ends when the opened screen is fully uncovered
  function play(look) {
    if (Background.reduceMotion.matches || skipped) {
      look.onCovered();
      return Promise.resolve();
    }
    const launch = next;
    if (turns) next = unlocked[(unlocked.indexOf(next) + 1) % unlocked.length];
    return run(launch, look);
  }

  // Play any launch once, over what is open now. It saves nothing, and works for locked
  // ones. It also plays when launches are off, because the player asked to see this one.
  function preview(launch, look) {
    return playing ? Promise.resolve() : run(launch, { ...look, onCovered: () => {}, isPreview: true });
  }

  function run(launch, { title, color, from, onCovered, caption = null, isPreview = false }) {
    return new Promise((resolve) => {
      const scene = makeScene(launch, title, color, from);
      const started = performance.now();
      let covered = false;
      let over = false;
      Background.launch(COVER_S);

      function cover() {
        if (!covered) onCovered();
        covered = true;
      }
      function end() {
        if (over) return;
        over = true;
        cover();
        Background.settle();
        playing = null;
        scene.remove();
        caption?.remove();
        resolve();
      }
      function frame(now) {
        if (over) return;
        const t = Math.max(0, now - started) / 1000;
        const exit = (t - COVER_S) / EXIT_S;
        if (exit >= 1) return end();
        scene.draw(Math.min(t, COVER_S), Math.max(0, exit));
        if (exit >= 0) cover();
        requestAnimationFrame(frame);
      }
      playing = { skip: end };
      if (isPreview) {
        scene.canvas.classList.add("preview");
        scene.canvas.addEventListener("click", end);
        if (caption) document.body.append(caption);
      }
      requestAnimationFrame(frame);
    });
  }

  // The first frames are slow, because the graphics card has to get ready.
  // So draw a few moments at startup, while the start cover hides them.
  async function warmUp() {
    const scene = makeScene(next, "Apollo", INK, { left: 0, top: 0, width: 10, height: 10 });
    for (const [t, exit] of [[0.1, 0], [0.5, 0], [0.8, 0], [1.2, 0], [COVER_S, 0.5]]) {
      scene.draw(t, exit);
      await new Promise(requestAnimationFrame);
    }
    scene.remove();
  }

  // Use the saved choices, without saving anything. Do this again after an
  // achievement opens a launch, so it joins in when they take turns.
  function use(settings) {
    if (settings.launch in LAUNCHES) chosen = next = settings.launch;
    turns = Boolean(settings.launch_turns);
    skipped = Boolean(settings.skip_launch);
    unlocked = settings.launches.filter((name) => name in LAUNCHES);
  }

  // These two give back the settings, or { error } if they couldn't be saved.
  // Picking one launch stops them from taking turns.
  function choose(name) {
    return save({ launch: name, launch_turns: false });
  }

  function takeTurns(on) {
    return save({ launch_turns: on });
  }

  function skipAll(on) {
    return save({ skip_launch: on });
  }

  async function save(changes) {
    const settings = await Bridge.call("save_settings", changes);
    if (!settings.error) use(settings);
    return settings;
  }

  return {
    play, preview, warmUp, use, choose, takeTurns, skipAll, drawOn, COVER_S, EXIT_S,
    skip: () => playing?.skip(),
    isPlaying: () => playing !== null,
    chosen: () => chosen,
    takesTurns: () => turns,
    isSkipped: () => skipped,
  };
})();
