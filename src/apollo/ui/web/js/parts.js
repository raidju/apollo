// =====================================================================
// parts.js: the parts of a song as columns. Each one is as wide as the part
// is long, and filled up to its best score. The home menu and an open song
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
    // A song with many parts scrolls sideways
    queueMicrotask(() => list.querySelector(".picked")?.scrollIntoView({ block: "nearest", inline: "nearest" }));
    return list;
  }

  function column(part, { key, name, isPicked, onPress }) {
    const how = easier(part);
    const b = keyed(button("column", [
      make("i"), make("span", "", part.name), " ", make("b", "", percent(part.best_hit_pct)), " ", make("small", "", how.replace(/^at /, "")),
    ], onPress), key);
    b.style.setProperty("--p", part.best_hit_pct || 0);
    b.style.setProperty("--long", Math.max(1, part.end_s - part.start_s));
    b.classList.toggle("empty", !part.best_hit_pct);
    b.classList.toggle("picked", isPicked);
    b.title = part.name;
    return named(b, `${name}, ${scoreInWords(part)}`);
  }

  // In the order the words are on the button
  function scoreInWords(part) {
    if (part.best_hit_pct === null) return "New";
    return `${[percent(part.best_hit_pct), easier(part).replace(/^at /, "")].filter(Boolean).join(", ")}. Best score`;
  }

  return { draw, scoreInWords };
})();
