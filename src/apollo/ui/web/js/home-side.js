// =====================================================================
// home-side.js: what the bar along the bottom shows while the home menu has
// the songs on the left edge (Appearance): the chosen song's name, and a
// tile for each part. home.js draws the rest, and home-side.css places it.
// =====================================================================

const HomeSide = (() => {
  const { make, button, named, keyed } = Dom;
  const { percent, easier } = Words;

  const NAME_SIZE = 62;        // units (see edges.js): the song name's size, and how far
  const NAME_SIZE_MIN = 28;    // it may shrink so a long name still fits
  const NAME_WIDTH = 350;
  const pen = document.createElement("canvas").getContext("2d");

  const about = (song, next) => make("div", "chosen-song", [songName(song.title), make("p", "", next)]);

  // As big as fits. A very long name gets two smaller lines.
  function songName(title) {
    const h = make("h2", "", title);
    pen.font = '100px "Dela Gothic One"';
    const size = Math.min(NAME_SIZE, (NAME_WIDTH / pen.measureText(title).width) * 100);
    h.style.setProperty("--size", Math.max(NAME_SIZE_MIN, Math.floor(size)));
    h.classList.toggle("long", size < NAME_SIZE_MIN);
    h.title = title;
    return h;
  }

  // One for each part, filled up to its best score
  function partTiles(song, onPlay) {
    return make("div", "parts", song.parts.map((part) => {
      const score = percent(part.best_hit_pct);
      const tile = keyed(button("part", [part.name, " ", make("b", "", score)], (b) => onPlay(part, b)), `part ${part.part_id}`);
      tile.style.setProperty("--p", part.best_hit_pct || 0);
      tile.classList.toggle("next", Boolean(song.next_up) && Words.isSamePlace(song.next_up, part));
      tile.title = part.best_hit_pct === null ? `${part.name}, not played yet` : `${part.name}, best ${score} ${easier(part)}`.trim();
      return named(tile, `Play ${part.name}, ${PartColumns.scoreInWords(part)}`);
    }));
  }

  return { about, partTiles };
})();
