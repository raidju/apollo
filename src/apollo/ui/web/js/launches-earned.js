// =====================================================================
// launches-earned.js: the launches that achievements open (achievements.py).
//
// Each one works like the three in launch.js: (scene, t, exit), turned to the
// slant, with 0, 0 in the middle of the window. At t = 1.4 the window has to be
// fully covered, and exit from 0 to 1 uncovers it.
//
// launch.js passes in its drawing and timing tools, so both files share them.
// =====================================================================

function makeEarnedLaunches(tools) {
  const {
    INK, BLUE, PANES, MARGIN,
    between, slowDown, slowBothEnds, overshoot, drawName, drawPane,
  } = tools;

  // ---------------- Shared by several launches ----------------

  // Cover the whole window with the first pane color
  function drawCover(scene, alpha) {
    const r = scene.reach + 100;
    drawPane(scene, PANES[0], -r, -r, 2 * r, 2 * r, alpha);
  }

  // Draw with everything scaled around the middle of the window
  function scaled(scene, x, y, paint) {
    const { pen } = scene;
    pen.save();
    pen.scale(Math.max(0.001, x), Math.max(0.001, y));
    paint();
    pen.restore();
  }

  // Draw the piece of the name from `left` to `right`, counted from its middle and
  // moved by dx, dy. A piece at either end also gets the room around the name.
  function drawPiece(scene, color, left, right, dx, dy, { alpha = 1, stretchX = 1, stretchY = 1 } = {}) {
    if (alpha <= 0) return;
    const { pen, name } = scene;
    const half = name.width / 2;
    const from = left <= -half ? -half - MARGIN : left;
    const to = right >= half ? half + MARGIN : right;
    if (to <= from) return;
    const picture = name.look(color, false);
    const sharpness = picture.width / (name.width + 2 * MARGIN);
    const width = to - from;
    pen.save();
    pen.globalAlpha = alpha;
    pen.translate((from + to) / 2 + dx, dy);
    pen.scale(stretchX, stretchY);
    pen.drawImage(
      picture,
      (from + half + MARGIN) * sharpness, 0, width * sharpness, picture.height,
      -width / 2, -name.size, width, name.size * 2,
    );
    pen.restore();
  }

  // The strips of the window that go with each letter. The first and last ones
  // reach past the edges.
  function letterStrips(scene) {
    const { letters } = scene.name;
    const far = scene.reach + 100;
    return letters.map(({ left }, i) => ({
      x: i ? left : -far,
      right: i < letters.length - 1 ? letters[i + 1].left : far,
    }));
  }

  // The same "random" numbers every time, from 0 to 1
  function scatter(number, seed) {
    const value = Math.sin(number * 127.1 + seed * 311.7) * 43758.5;
    return value - Math.floor(value);
  }

  return {
    // The letters drop in one at a time, then each takes its strip of the window away
    letters(scene, t, exit) {
      const { name, color, reach } = scene;
      const { letters } = name;
      const count = letters.length;
      const tall = 2 * reach + 200;
      const away = (i) => (i % 2 ? -1 : 1) * between(exit, (i / count) * 0.25, 0.75 + (i / count) * 0.25) ** 3 * (tall + 100);

      if (!exit) drawCover(scene, between(t, 1, 1.3));
      else letterStrips(scene).forEach(({ x, right }, i) => {
        drawPane(scene, PANES[i % 2], x, -tall / 2 + away(i), right - x + 1, tall, 1);
      });

      letters.forEach(({ left, right }, i) => {
        const start = 0.1 + (i / count) * 0.55;
        const fallen = between(t, start, start + 0.26);
        if (!fallen) return;
        const y = exit ? away(i) : -(1 - fallen ** 2) * (reach + 100);
        const landing = between(t, start + 0.26, start + 0.44);
        const flat = 1 - 0.22 * Math.sin(landing * Math.PI) * (1 - landing);   // it squashes as it lands
        for (let j = 1; j < 5 && fallen < 1; j++) {
          drawPiece(scene, i % 2 ? BLUE : color, left, right, 0, y - j * 60 * fallen, { alpha: 0.13 * (5 - j) });
        }
        drawPiece(scene, INK, left, right, 0, y + (1 - flat) * name.size * 0.4, { stretchX: 2 - flat, stretchY: flat });
      });
    },

    // One line draws itself, the name grows out of it, and the line wipes across
    line(scene, t, exit) {
      const { pen, name, color, reach } = scene;
      const far = reach + 100;
      const wipe = -far + slowBothEnds(exit) * 2 * far;
      const base = name.size * 0.46;                        // where the line is, under the name

      pen.save();
      if (exit) {
        pen.beginPath();
        pen.rect(wipe, -far, 2 * far, 2 * far);
        pen.clip();
      }
      drawCover(scene, between(t, 0.95, 1.25));
      if (t > 0.42) {
        pen.beginPath();
        pen.rect(-far, -far, 2 * far, far + base);          // nothing shows below the line
        pen.clip();
        [BLUE, color, INK].forEach((nameColor, i) => {
          const behind = 2 - i;
          const risen = overshoot(between(t, 0.42 + i * 0.09, 0.78 + i * 0.09));
          const lag = behind * name.size * 0.16 * Math.sin(between(t, 0.5, 1) * Math.PI);
          const alpha = behind ? 1 - between(t, 0.9, 1.1) : 1;
          if (risen > 0) drawName(scene, nameColor, 0, (1 - risen) * name.size * 1.1 - lag, { alpha });
        });
      }
      pen.restore();

      if (exit) {
        drawPane(scene, INK, wipe - 3, -far, 6, 2 * far, 1);
      } else {
        const drawn = slowDown(between(t, 0.05, 0.4));
        const shrunk = slowBothEnds(between(t, 0.7, 1));
        const width = 2 * far + (name.width - 2 * far) * shrunk;
        drawPane(scene, INK, -width / 2, base, width * drawn, 6, 1 - between(t, 1.15, 1.35));
      }
    },

    // Outlines spread out above and below, then fold into one solid name
    echo(scene, t, exit) {
      const { name, color } = scene;
      const COPIES = 7;
      const spread = exit
        ? slowBothEnds(exit) * 2.6
        : slowDown(between(t, 0.06, 0.5)) * (1 - overshoot(between(t, 0.68, 1.02)));
      const appear = between(t, 0.06, 0.2);

      drawCover(scene, between(t, 1, 1.3) * (1 - between(exit, 0.2, 0.75)));
      for (let k = COPIES; k > 0 && Math.abs(spread) > 0.01; k--) {
        for (const side of [-1, 1]) {
          const alpha = (1 - k / (COPIES + 1)) * appear * (1 - between(exit, 0.6, 1));
          drawName(scene, k % 2 ? color : BLUE, side * k * 46 * spread, side * k * name.size * 0.36 * spread, { alpha, outlined: true });
        }
      }
      const solid = between(t, 0.8, 1.06);
      drawName(scene, INK, 0, 0, { alpha: appear * (1 - solid), outlined: true });
      drawName(scene, INK, 0, 0, { alpha: solid * (1 - between(exit, 0.1, 0.5)) });
    },

    // Broken pieces drift together into the name, then the whole window breaks
    shatter(scene, t, exit) {
      const { pen, name, color, reach } = scene;
      const COLORS = [INK, color, BLUE];

      // Half of a rectangle, cut corner to corner: the lower right or the upper left
      function cutTriangle(x, y, width, height, lower) {
        const edge = 0.8;                                   // a little overlap hides the seams
        pen.beginPath();
        pen.moveTo(lower ? x + width + edge : x - edge, lower ? y + height + edge : y - edge);
        pen.lineTo(x + width + edge, y - edge);
        pen.lineTo(x - edge, y + height + edge);
        pen.closePath();
      }

      if (!exit) {
        drawCover(scene, between(t, 1, 1.28));
      } else {
        const COLUMNS = 12;
        const ROWS = 8;
        const width = (2 * reach + 200) / COLUMNS;
        const height = (2 * reach + 200) / ROWS;
        pen.fillStyle = PANES[0];
        pen.globalAlpha = 1 - between(exit, 0.55, 0.95);
        for (let i = 0; i < COLUMNS * ROWS * 2; i++) {
          const x = (Math.floor(i / 2) % COLUMNS - COLUMNS / 2) * width;
          const y = (Math.floor(i / 2 / COLUMNS) - ROWS / 2) * height;
          const late = scatter(i, 1) * 0.25;
          const flown = between(exit, late, 0.75 + late) ** 2;
          const dx = x * flown * 2.2;
          const dy = (y + (scatter(i, 2) - 0.5) * 500) * flown * 3.4;
          cutTriangle(x + dx, y + dy, width, height, i % 2);
          pen.fill();
        }
        pen.globalAlpha = 1;
      }

      const COLUMNS = 14;
      const ROWS = 3;
      const width = (name.width * 1.06) / COLUMNS;
      const height = (name.size * 1.12) / ROWS;
      const leaving = exit ** 2;
      for (let i = 0; i < COLUMNS * ROWS * 2; i++) {
        const column = Math.floor(i / 2) % COLUMNS;
        const row = Math.floor(i / 2 / COLUMNS);
        const start = 0.05 + scatter(i, 1) * 0.25;
        const alpha = between(t, start, start + 0.12) * (1 - between(exit, 0.5, 0.95));
        if (alpha <= 0) continue;
        const apart = 1 - slowDown(between(t, start, 0.75 + scatter(i, 4) * 0.2));
        const solid = between(t, 0.95 + column * 0.01, 1.1 + column * 0.01);
        pen.save();
        pen.translate((scatter(i, 2) - 0.5) * 2600 * (apart + leaving * 1.1), (scatter(i, 3) - 0.5) * 1700 * (apart + leaving * 1.3));
        cutTriangle((column - COLUMNS / 2) * width, (row - ROWS / 2) * height, width, height, i % 2);
        pen.clip();
        drawName(scene, COLORS[i % 3], 0, 0, { alpha: alpha * (1 - solid) });
        drawName(scene, INK, 0, 0, { alpha: alpha * solid });
        pen.restore();
      }
    },

    // Every letter spins on its own reel. They stop from left to right
    reels(scene, t, exit) {
      const { name, color, reach } = scene;
      const { letters } = name;
      const count = letters.length;
      const COLORS = [INK, color, BLUE];
      const apart = name.size * 1.05;                       // from one copy on the reel to the next
      const tall = 2 * reach + 200;
      const away = (i) => between(exit, (i / count) * 0.3, 0.7 + (i / count) * 0.3) ** 3 * (tall + 100);
      const appear = between(t, 0.04, 0.2);

      if (!exit) drawCover(scene, between(t, 0.95, 1.25));
      else letterStrips(scene).forEach(({ x, right }, i) => {
        drawPane(scene, PANES[i % 2], x, -tall / 2 + away(i), right - x + 1, tall, 1);
      });

      letters.forEach(({ left, right }, i) => {
        const stopsAt = 0.55 + (i / count) * 0.55;
        const spin = 1 - slowDown(between(t, 0.04, stopsAt));
        const turned = spin * (9 + (i % 3) * 2);            // copies still to go past
        const nearest = Math.round(turned);
        const blur = between(spin, 0, 0.35);
        const others = appear * (1 - between(t, stopsAt - 0.05, stopsAt + 0.2));
        for (let k = -3; k <= 3; k++) {
          if (k === 0 && nearest === 0) continue;
          const y = (k + turned - nearest) * apart;
          const reelColor = COLORS[(((k - nearest) % 3) + 3) % 3];
          const alpha = others * (1 - Math.min(1, Math.abs(y) / 700)) * (1 - 0.5 * blur);   // dimmer while it races, so it doesn't flash
          drawPiece(scene, reelColor, left, right, 0, y, { alpha: alpha * 0.75 });
          if (blur > 0.1) drawPiece(scene, reelColor, left, right, 0, y - 30 * blur, { alpha: alpha * 0.25 });
        }
        if (nearest !== 0) return;
        const pop = 1 + 0.12 * Math.sin(between(t, stopsAt - 0.02, stopsAt + 0.14) * Math.PI);
        drawPiece(scene, INK, left, right, 0, turned * apart + away(i), { alpha: appear, stretchX: pop, stretchY: pop });
      });
    },

    // Big slabs slam in from both sides, each with its slice of the name
    slabs(scene, t, exit) {
      const { name, color, reach } = scene;
      const ORDER = [4, 3, 5, 2, 6, 1, 7, 0, 8];            // from the middle to the outside
      const tall = 2 * reach + 200;
      const width = tall / ORDER.length;
      ORDER.forEach((slab, i) => {
        const x = -tall / 2 + slab * width;
        const side = slab % 2 ? -1 : 1;
        const start = 0.08 + i * 0.055;
        const landed = between(t, start, start + 0.34);
        const bounce = between(t, start + 0.34, start + 0.5);
        const y = side * (
          (1 - landed ** 2.2) * (tall + 50)
          - Math.sin(bounce * Math.PI) * 22 * (1 - bounce)
          - between(exit, i * 0.035, 0.7 + i * 0.035) ** 3 * (tall + 100)
        );
        const inName = x + width > -name.width / 2 - MARGIN && x < name.width / 2 + MARGIN;
        // Taller than the window, so the bounce never shows an edge
        drawPane(scene, PANES[slab % 2], x, -tall / 2 - 30 + y, width + 1, tall + 60, 1);
        const flash = between(t, start + 0.3, start + 0.34) * (1 - between(t, start + 0.36, start + 0.62));
        if (!exit) drawPane(scene, slab % 2 ? color : BLUE, x, -tall / 2 - 30 + y, width + 1, tall + 60, flash * 0.4);
        if (inName) drawPiece(scene, INK, x, x + width, 0, y);
      });
    },

    // Pulled out long like tape, then it snaps back. It leaves like an old TV switching off
    stretch(scene, t, exit) {
      const { color, reach } = scene;
      const far = reach + 100;
      const snap = between(t, 0.42, 0.6) ** 2;
      const wobble = t > 0.6 ? Math.exp(-between(t, 0.6, 1.1) * 5) * Math.cos((t - 0.6) * 32) : 0;
      const pulled = 0.02 + slowDown(between(t, 0.06, 0.4)) * 5;
      let wide = pulled + (1 - pulled) * snap + wobble * 0.22;
      let high = 0.12 + 0.88 * snap - wobble * 0.16;

      if (exit) {
        const flat = slowBothEnds(between(exit, 0, 0.55));  // first to a line, then to a dot
        const short = 1 - slowBothEnds(between(exit, 0.5, 1));
        scaled(scene, short, 1 - flat * 0.994, () => drawCover(scene, 1));
        wide = short * (1 + between(exit, 0, 0.55) * 1.6);
        high = 1 - flat * 0.994;
        scaled(scene, wide, high, () => drawName(scene, INK, 0, 0));
        drawPane(scene, INK, -far * short, -2.5, 2 * far * short, 5, between(exit, 0.3, 0.55) * (1 - between(exit, 0.9, 1)));
        return;
      }
      drawCover(scene, between(t, 0.95, 1.25));
      scaled(scene, wide, high, () => {
        const alpha = 0.6 * (1 - between(t, 0.7, 0.95)) * between(t, 0.04, 0.12);
        const apart = 34 * (1 - between(t, 0.6, 0.95));
        drawName(scene, color, 0, -apart, { alpha });
        drawName(scene, BLUE, 0, apart, { alpha });
        drawName(scene, INK, 0, 0, { alpha: between(t, 0.04, 0.12) });
      });
    },

    // Rows, Slice and Roll in one: the name rolls in and gets cut up while rows of it
    // fan out, it locks back together, and the window splits along the cut
    mix(scene, t, exit) {
      const { pen, name, color, reach } = scene;
      const far = reach + 500;
      const gap = slowBothEnds(exit) * (reach + 200);       // how far the two halves have split
      const slip = gap * 0.26;

      // The rows behind the name. The ones above the cut leave upward, the rest downward
      const rowHeight = name.size * 1.02;
      const rowCount = Math.ceil((reach + rowHeight) / rowHeight);
      const spread = overshoot(between(t, 0.6, 0.86));
      const step = name.width + name.size * 0.55;
      const copies = Math.max(5, Math.ceil((2 * reach + name.width) / step) + 1);
      const loop = step * copies;
      const covered = between(t, 1, 1.3);
      for (let k = -rowCount; k <= rowCount; k++) {
        const half = k < 0 ? -1 : 1;
        const paneY = k * rowHeight + half * gap;
        if (k) {
          drawPane(scene, PANES[Math.abs(k) % 2], -far + half * slip, paneY - rowHeight / 2 - 1, 2 * far, rowHeight + 2, covered);
        } else {
          drawPane(scene, PANES[0], -far - slip, -gap - rowHeight / 2, 2 * far, rowHeight / 2 + 0.5, covered);
          drawPane(scene, PANES[0], -far + slip, gap, 2 * far, rowHeight / 2 + 0.5, covered);
        }
        if (!k || t < 0.6) continue;

        const way = k % 2 ? -1 : 1;
        const late = Math.abs(k) * 0.03;
        const away = half * slip + way * between(exit, late, 0.8 + late) ** 3 * 1500;
        const run = way * (t * 40 - (1 - slowDown(between(t, 0.6, 1.3))) * step * 1.9);
        const fade = 1 - between(exit, 0.6, 0.95);
        const lit = between(t, 0.8 + Math.abs(k) * 0.08, 1.02 + Math.abs(k) * 0.08);
        const rowColor = k % 2 ? color : BLUE;
        const y = k * rowHeight * spread + half * gap;
        for (let j = 0; j < copies; j++) {
          const along = run + j * step + (k % 2 ? step / 2 : 0);
          const x = (((along % loop) + loop) % loop) - loop / 2 + away;
          if (Math.abs(x) > reach + name.width / 2) continue;
          drawName(scene, rowColor, x, y, { alpha: 0.75 * between(t, 0.6, 0.76) * fade, outlined: true });
          drawName(scene, rowColor, x, y, { alpha: 0.32 * lit * fade });
        }
      }

      // The barrel the name rolls in on
      const COLORS = [INK, color, BLUE];
      const RADIUS = 430;
      const APART = 0.5;
      const turns = (1 - slowDown(between(t, 0.03, 0.58))) * 15;
      const nearest = Math.round(turns);
      const blur = between(turns * APART, 0, 3);
      const appear = between(t, 0.03, 0.2);
      const barrel = appear * (1 - between(t, 0.54, 0.68));
      for (let k = -3; k <= 3 && barrel > 0; k++) {
        const angle = (k - (turns - nearest)) * APART;
        if (Math.abs(angle) > 1.5 || (k === 0 && nearest === 0)) continue;
        const squash = Math.cos(angle);
        const y = Math.sin(angle) * RADIUS;
        const nameColor = COLORS[(((k + nearest) % 3) + 3) % 3];
        // Dim while they race past. Brighter names flash more than 3 times a second, which
        // can cause a seizure (WCAG 2.3.1).
        const alpha = barrel * squash ** 2 * (1 - 0.78 * Math.min(1, blur * 5));
        drawName(scene, nameColor, 0, y, { alpha: alpha * 0.9, squash });
        for (const side of blur > 0.15 ? [-1, 1] : []) {
          drawName(scene, nameColor, 0, y + side * 26 * blur, { alpha: alpha * 0.25 * blur, squash });
        }
      }
      if (nearest !== 0) return;
      if (t < 0.64) {
        const click = 1 + 0.09 * Math.sin(between(t, 0.56, 0.68) * Math.PI);
        scaled(scene, click, click, () => {
          drawName(scene, INK, 0, -Math.sin(turns * APART) * RADIUS, { alpha: appear, squash: Math.cos(turns * APART) });
        });
        return;
      }

      // The name cut in pieces, above the cut and then below it
      const PIECES = 5;
      const PIECE_COLORS = [color, BLUE, INK, color, BLUE];
      const height = (name.size * 1.1) / PIECES;
      const top = -name.size * 0.55;
      for (const half of [-1, 1]) {
        for (let i = 0; i < PIECES; i++) {
          const y0 = half < 0 ? top + i * height : Math.max(top + i * height, 0);
          const y1 = half < 0 ? Math.min(top + (i + 1) * height, 0) : top + (i + 1) * height;
          if (y1 <= y0) continue;
          const opens = slowDown(between(t, 0.64 + i * 0.018, 0.78 + i * 0.018));
          const closes = overshoot(between(t, 0.9 + i * 0.025, 1.08 + i * 0.025));
          const open = opens * (1 - closes);
          const dx = (i % 2 ? 1 : -1) * (190 + i * 30) * open;
          const solid = Math.max(1 - between(t, 0.64, 0.7), between(t, 1.02 + i * 0.025, 1.12 + i * 0.025));
          pen.save();
          pen.translate(dx + half * slip, (i - 2) * height * 0.3 * open + half * gap);
          pen.beginPath();
          pen.rect(-far, y0 - 0.4, 2 * far, y1 - y0 + 0.8);
          pen.clip();
          for (let echo = 1; echo < 4 && open > 0.03; echo++) {
            drawName(scene, PIECE_COLORS[i], -dx * 0.16 * echo, 0, { alpha: 0.16 * (4 - echo) });
          }
          drawName(scene, PIECE_COLORS[i], 0, 0, { alpha: 1 - solid });
          drawName(scene, INK, 0, 0, { alpha: solid });
          pen.restore();
        }
      }
      const cut = slowDown(between(t, 1.18, 1.34));
      for (const half of [-1, 1]) {
        drawPane(scene, INK, -far, half * gap - 2, 2 * far * cut, 4, cut && 1 - exit);
      }
    },

    // The name rides a wave until it settles. The wave comes back to clear the window
    wave(scene, t, exit) {
      const { name, color, reach } = scene;
      const far = reach + 100;
      const tall = 2 * far;
      // How far down a place along the slant has gone, from 0 at the left to 1 at the right
      function swept(place) {
        const gone = between(exit, place * 0.45, 0.55 + place * 0.45);
        return gone ** 3 * (tall + 100) - Math.sin(gone * Math.PI) * 70;
      }

      if (!exit) {
        drawCover(scene, between(t, 1, 1.28));
      } else {
        const STRIPS = 36;
        const width = tall / STRIPS;
        for (let i = 0; i < STRIPS; i++) {
          // Longer than the window, because the wave lifts each strip before it falls
          drawPane(scene, PANES[0], -far + i * width, -far + swept(i / STRIPS), width + 1.5, tall + 80, 1);
        }
      }

      const STRIPS = 44;
      const width = name.width / STRIPS;
      [INK, color, BLUE].map((nameColor, behind) => [nameColor, behind]).reverse().forEach(([nameColor, behind]) => {
        if (behind && (exit || t > 1.15)) return;
        for (let i = 0; i < STRIPS; i++) {
          const x = -name.width / 2 + i * width;
          const start = (i / STRIPS) * 0.2;
          const appear = between(t - start - behind * 0.03, 0.05, 0.2);
          const swing = 230 * (1 - slowDown(between(t - start - behind * 0.05, 0.1, 1)));
          const y = exit ? swept((x + far) / tall) : Math.sin(i * 0.2 - t * 13 + behind * 0.35) * swing;
          const alpha = appear * (behind ? 0.5 * (1 - between(t, 0.8, 1.1)) : 1);
          drawPiece(scene, nameColor, x - 0.6, x + width + 0.6, (1 - appear) * -160, y, { alpha });
        }
      });
    },

    // It starts far too close, lands hard, and then you fly through it
    zoom(scene, t, exit) {
      const { color } = scene;
      const COLORS = [INK, color, BLUE];
      const shaking = t > 0.56 && t < 0.8;
      const shake = shaking ? Math.sin((t - 0.56) * 80) * 12 * (1 - between(t, 0.56, 0.8)) : 0;

      drawCover(scene, between(t, 0.95, 1.25) * (1 - between(exit, 0.25, 0.8)));
      for (let i = 5; i >= 0; i--) {                        // the copies behind it, then the name
        const landed = slowDown(between(t, 0.08 + i * 0.035, 0.56 + i * 0.05));
        if (!landed || (i && t > 0.95 && !exit)) continue;
        const size = (1 + (1 - landed) * 7) * (1 + exit ** 3 * (16 + i * 3));
        const strength = i ? 0.22 * (exit || 1 - between(t, 0.6, 0.95)) : between(t, 0.08, 0.3);
        const nameColor = i ? COLORS[1 + (i % 2)] : INK;
        scaled(scene, size, size, () => {
          drawName(scene, nameColor, 0, shake / size, { alpha: strength * (1 - between(exit, 0.35, 0.9)) });
        });
      }
      const ring = between(t, 0.56, 1.05);                  // outlines burst out where it landed
      for (let i = 0; i < 3 && ring > 0 && ring < 1; i++) {
        const size = 1 + slowDown(ring) * (0.25 + i * 0.28);
        scaled(scene, size, size, () => drawName(scene, COLORS[i], 0, 0, { alpha: (1 - ring) * 0.8, outlined: true }));
      }
    },

    // Names rush out of the distance toward you, and the last one stays
    tunnel(scene, t, exit) {
      const { color } = scene;
      const colorOf = (i) => (i % 2 ? BLUE : color);

      drawCover(scene, between(t, 0.95, 1.25) * (1 - between(exit, 0.3, 0.8)));
      for (let i = 0; i < 11 && !exit; i++) {
        const near = between(t, 0.02 + i * 0.055, 0.5 + i * 0.055);
        if (near <= 0 || near >= 1) continue;
        const size = 0.04 + near ** 3 * 7;
        const alpha = Math.min(1, near * 3) * (1 - near);
        scaled(scene, size, size, () => drawName(scene, colorOf(i), 0, 0, { alpha, outlined: i % 3 > 0 }));
      }
      const here = between(t, 0.5, 0.98);
      if (here > 0) {
        const size = (0.02 + overshoot(here) * 0.98) * (1 + exit ** 3 * 12);
        const alpha = Math.min(1, here * 2) * (1 - between(exit, 0.4, 0.85));
        scaled(scene, size, size, () => drawName(scene, INK, 0, 0, { alpha }));
      }
      for (let i = 1; i < 5 && exit; i++) {
        const near = between(exit, i * 0.07, 0.75 + i * 0.06);
        const size = 1 + near ** 3 * 12;
        const alpha = 0.6 * (1 - near) * between(exit, 0, 0.1);
        scaled(scene, size, size, () => drawName(scene, colorOf(i), 0, 0, { alpha, outlined: true }));
      }
    },
  };
}
