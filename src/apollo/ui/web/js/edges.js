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
  // Before the first song, that corner is drawn out so it reaches past both ends of the
  // cut corner of the big Add songs button inside it. Both run at 45 degrees.
  const FIRST_SLANT = [152, 152];
  const ADD_CUT = 100;
  // The home menu has one glass: a bar for the chosen song (js/home.js says how tall), which
  const TONIGHT_TOP = 156;    // turns up into tonight's plan on the right, as far as the plan needs and
                              // never above this (home.css has the same numbers)
  const TONIGHT_WIDTH = 330;
  // The home menu with the songs on the side (home-side.css has the same numbers)
  const SIDE_SLANT = [124, 86];   // the corner where the list meets the bar: this far across and up
  const SIDE_TONIGHT_TOP = 186;
  const SIDE_TONIGHT_WIDTH = 292;
  const PANEL_LEFT = 282;     // the open screen (screens.css has the same numbers)
  const PANEL_TOP = 160;
  const SMALL_PANEL = [620, 490];   // the tuner: this wide and tall

  const home = document.getElementById("home");

  // Each edge is one line around the glass. The first and last points are on
  // the window's border, and `border` closes the shape along it.
  function shapes(w, h) {
    const barTop = h - BAR_HEIGHT;
    const tonightLeft = w - TONIGHT_WIDTH;
    const isSide = home.classList.contains("side");
    const [across, up] = isSide ? SIDE_SLANT : FIRST_SLANT;
    // With a screen open, only the song list is left, down to the bottom of the window
    if (document.body.classList.contains("open")) {
      const [wide, tall] = SMALL_PANEL;
      const isSmall = document.getElementById("panel").classList.contains("small");
      const left = isSmall ? w - wide : PANEL_LEFT;
      const bottom = PANEL_TOP + tall;
      const end = isSmall ? [[left, bottom - 60], [left + 60, bottom], [w, bottom]] : [[left, h]];
      return {
        songsEdge: {
          line: [[0, LIST_TOP], [196, LIST_TOP], [LIST_WIDTH, LIST_TOP + 58], [LIST_WIDTH, h]],
          border: [[0, h]],
        },
        panelEdge: {
          line: [[w, PANEL_TOP], [left + 60, PANEL_TOP], [left, PANEL_TOP + 60], ...end],
          border: isSmall ? [] : [[w, h]],
        },
      };
    }
    if (isSide || home.classList.contains("first-time")) {
      const left = w - SIDE_TONIGHT_WIDTH;
      const tonightEdge = {
        line: [[w, SIDE_TONIGHT_TOP], [left + 60, SIDE_TONIGHT_TOP], [left, SIDE_TONIGHT_TOP + 60], [left, barTop]],
        border: [[w, barTop]],
      };
      return {
        ...(isSide && { tonightEdge }),
        songsEdge: {
          line: [
            [0, LIST_TOP], [196, LIST_TOP], [LIST_WIDTH, LIST_TOP + 58],
            [LIST_WIDTH, barTop - up], [LIST_WIDTH + across, barTop], [w, barTop],
          ],
          border: [[w, h], [0, h]],
        },
      };
    }
    const { bar = 214, tonight = 0 } = home.dataset;    // not there yet while Apollo starts
    const top = h - bar;
    const tonightTop = Math.max(TONIGHT_TOP, h - tonight);
    const rise = home.classList.contains("low-plan") ? [[w, top]] : [
      [tonightLeft - 60, top], [tonightLeft, top - 60], [tonightLeft, tonightTop + 60], [tonightLeft + 60, tonightTop], [w, tonightTop],
    ];
    return {
      songsEdge: {
        line: [[0, top], ...rise],
        border: [[w, h], [0, h]],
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
    // Tonight has no frost when the songs are on the side: the words show through it.
    // The frost behind the glass, and the holes it leaves in the scanlines (background.css).
    const { songsEdge, panelEdge = "" } = outlines;
    // Each is set on its own element. On the whole field, every word of the pole is worked out again.
    const set = (selector, name, value) => document.querySelector(selector).style.setProperty(name, value);
    set(".frost", "--frost", `path("${songsEdge}")`);
    set(".panel-frost", "--panel-frost", `path("${panelEdge}")`);
    set(".scanlines", "--no-glass", `path(evenodd, "M0,0H${window.innerWidth}V${window.innerHeight}H0Z${songsEdge}${panelEdge}")`);
  }

  // The shape of the big Add songs button (home.css places it)
  function drawAddFirst(unit) {
    const box = home.querySelector(".add-first");
    if (!box) return;
    const [w, h] = [box.offsetWidth / unit, box.offsetHeight / unit];
    const corners = [[0, 0], [w, 0], [w, h], [ADD_CUT, h], [0, h - ADD_CUT]];
    box.querySelector("polygon").setAttribute("points", corners.map(([x, y]) => [x * unit, y * unit]).join(" "));
  }

  window.addEventListener("resize", draw);
  return { draw };
})();
