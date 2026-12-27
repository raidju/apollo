// =====================================================================
// parts.js: the parts of a song as columns. Each one is as wide as the part
// is long, filled up to its best score, and shows its notes: time goes across
// and pitch goes up. The home menu and an open song
// both use them (the look is in song.css).
//
//   PartColumns.draw(song, (part) => ({ key, name, isPicked, onPress }))
// =====================================================================

const PartColumns = (() => {
  const { make, button, named, keyed } = Dom;
  const { percent, easier } = Words;

  function draw(song, about) {
    const list = make("div", "columns", song.parts.map((part) => column(part, about(part))));
    list.setAttribute("role", "group");
    list.setAttribute("aria-label", "Parts of this song");
    drawNotes(song, list);
    // A song with many parts scrolls sideways
    queueMicrotask(() => list.querySelector(".picked")?.scrollIntoView({ block: "nearest", inline: "nearest" }));
    return list;
  }

  function column(part, { key, name, isPicked, onPress }) {
    const how = easier(part);
    const b = keyed(button("column", [
      make("i"), noteMap(), make("span", "", part.name), " ", make("b", "", percent(part.best_hit_pct)), " ", make("small", "", how.replace(/^at /, "")),
    ], onPress), key);
    b.style.setProperty("--p", part.best_hit_pct || 0);
    b.style.setProperty("--long", Math.max(1, part.end_s - part.start_s));
    b.classList.toggle("empty", !part.best_hit_pct);
    b.classList.toggle("picked", isPicked);
    b.title = part.name;
    return named(b, `${name}, ${scoreInWords(part)}`);
  }

  // ---------------- The notes ----------------

  const SVG = "http://www.w3.org/2000/svg";
  const charts = new Map();    // song id: its notes, or a promise of them

  function noteMap() {
    const svg = document.createElementNS(SVG, "svg");
    svg.setAttribute("viewBox", "0 0 100 100");
    svg.setAttribute("preserveAspectRatio", "none");
    svg.setAttribute("aria-hidden", "true");
    svg.append(document.createElementNS(SVG, "path"));
    return svg;
  }

  // Python has the tab. It is asked for once for each song, and a column works without it.
  async function drawNotes(song, list) {
    if (!charts.has(song.id)) {
      charts.set(song.id, Bridge.call("get_chart", song.id).then(({ chart }) => notesOf(chart)).catch(() => {
        charts.delete(song.id);
        return [];
      }));
    }
    const waiting = charts.get(song.id);
    const notes = Array.isArray(waiting) ? waiting : await waiting;
    if (charts.has(song.id)) charts.set(song.id, notes);
    if (!notes.length) return;
    const pitches = notes.map((n) => n.pitch);
    const [low, high] = [pitches.reduce((a, b) => Math.min(a, b)), pitches.reduce((a, b) => Math.max(a, b))];
    const tall = Math.max(7, Math.min(12, 100 / (high - low + 1)));
    song.parts.forEach((part, i) => {
      const across = (s) => (100 * (s - part.start_s)) / (part.end_s - part.start_s);
      const shapes = notes.filter((n) => n.start_s >= part.start_s && n.start_s < part.end_s).map((n) => {
        const left = across(n.start_s);
        const wide = Math.max(0.5, Math.min(100, across(n.end_s)) - left - 0.25);
        const top = high === low ? 44 : ((high - n.pitch) / (high - low)) * (100 - tall);
        return `M${left.toFixed(2)} ${top.toFixed(2)}h${wide.toFixed(2)}v${(tall * 0.8).toFixed(2)}h${-wide.toFixed(2)}z`;
      });
      list.children[i].querySelector("path").setAttribute("d", shapes.join(""));
    });
  }

  const notesOf = (chart) => chart.notes.map((n) => ({ start_s: n.start_s, end_s: n.end_s, pitch: chart.tuning[n.string] + n.fret }));

  // In the order the words are on the button
  function scoreInWords(part) {
    if (part.best_hit_pct === null) return "New";
    return `${[percent(part.best_hit_pct), easier(part).replace(/^at /, "")].filter(Boolean).join(", ")}. Best score`;
  }

  return { draw, scoreInWords };
})();
