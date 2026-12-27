// =====================================================================
// edges.js: draws the glass edges of the home menu and of an open screen.
// Their corners are cut at a slant, so each edge is a list of points.
// The points are worked out here again whenever the window changes size.
//
// Sizes are in "units". One unit is 1 px in a 1400 x 800 window, and
// grows with the window (--u in tokens.css).
// =====================================================================

const Edges = (() => {
  const LIST_TOP = 86;        // where the song list starts, under the header
  const LIST_WIDTH = 254;
  const BAR_HEIGHT = 158;     // the bar along the bottom
  const SLANT = [124, 86];    // the corner where the list meets the bar: this far across and up
  const ADD_GAP = 40;         // from the glass to the big Add songs button, the same on every side
  const TONIGHT_TOP = 186;
  const TONIGHT_WIDTH = 292;
  const PANEL_LEFT = 282;     // the open screen (screens.css has the same numbers)
  const PANEL_TOP = 160;

  const home = document.getElementById("home");

  // Each edge is one line around the glass. The first and last points are on
  // the window's border, and `border` closes the shape along it.
  function shapes(w, h) {
    const barTop = h - BAR_HEIGHT;
    const tonightLeft = w - TONIGHT_WIDTH;
    // With a screen open, only the song list is left, down to the bottom of the window
    if (document.body.classList.contains("open")) {
      return {
        songsEdge: {
          line: [[0, LIST_TOP], [196, LIST_TOP], [LIST_WIDTH, LIST_TOP + 58], [LIST_WIDTH, h]],
          border: [[0, h]],
        },
        panelEdge: {
          line: [[w, PANEL_TOP], [PANEL_LEFT + 60, PANEL_TOP], [PANEL_LEFT, PANEL_TOP + 60], [PANEL_LEFT, h]],
          border: [[w, h]],
        },
      };
    }
    return {
      songsEdge: {
        line: [
          [0, LIST_TOP], [196, LIST_TOP], [LIST_WIDTH, LIST_TOP + 58],
          [LIST_WIDTH, barTop - SLANT[1]], [LIST_WIDTH + SLANT[0], barTop], [w, barTop],
        ],
        border: [[w, h], [0, h]],
      },
      tonightEdge: {
        line: [
          [w, TONIGHT_TOP], [tonightLeft + 60, TONIGHT_TOP],
          [tonightLeft, TONIGHT_TOP + 60], [tonightLeft, barTop],
        ],
        border: [[w, barTop]],
      },
    };
  }

  function draw() {
    const unit = home.querySelector(".unit").getBoundingClientRect().width / 100;
    const w = window.innerWidth / unit;
    const h = window.innerHeight / unit;
    const inPx = (points) => points.map(([x, y]) => [x * unit, y * unit]);
    const outlines = {};
    for (const [id, { line, border }] of Object.entries(shapes(w, h))) {
      const edge = document.getElementById(id);
      const around = inPx([...line, ...border]);
      outlines[id] = `M${around.join("L")}Z`;
      const corners = around.map(([x, y]) => `${x}px ${y}px`);
      edge.querySelector(".glass").style.clipPath = `polygon(${corners.join(", ")})`;
      edge.querySelector("polyline").setAttribute("points", inPx(line).join(" "));
    }
    drawAddFirst(unit);
    // The frost behind the glass, and the holes it leaves in the scanlines (background.css).
    // Tonight has no frost: the words show through it.
    const { songsEdge, panelEdge = "" } = outlines;
    const field = document.getElementById("field").style;
    field.setProperty("--frost", `path("${songsEdge}")`);
    field.setProperty("--panel-frost", `path("${panelEdge}")`);
    field.setProperty("--no-glass", `path(evenodd, "M0,0H${window.innerWidth}V${window.innerHeight}H0Z${songsEdge}${panelEdge}")`);
  }

  // The big Add songs button, one even step inside the glass around it. Its cut corner
  // is shorter than the one outside it, like the inner curve of a rounded frame.
  function drawAddFirst(unit) {
    const box = home.querySelector(".add-first");
    if (!box) return;
    const [w, h] = [box.offsetWidth / unit, box.offsetHeight / unit];
    const [across, up] = SLANT;
    const long = Math.hypot(across, up);
    const cutX = across - (ADD_GAP * (across + up - long)) / up;
    const cutY = (cutX * up) / across;
    const corners = [[0, 0], [w, 0], [w, h], [cutX, h], [0, h - cutY]];
    box.querySelector("polygon").setAttribute("points", corners.map(([x, y]) => [x * unit, y * unit]).join(" "));
  }

  window.addEventListener("resize", draw);
  return { draw };
})();
