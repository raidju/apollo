// =====================================================================
// words.js: how songs, scores and times are shown, the same on every screen.
// =====================================================================

const Words = (() => {
  // Soft on purpose: brighter ones were turned down
  const COLORS = ["#dc5a8c", "#d89a5a", "#afc765", "#52b89b", "#6c8fdc", "#9279d4"];
  const colorOf = (song) => COLORS[Math.floor((song.hue / 360) * COLORS.length) % COLORS.length];

  const CHORDS = { as_played: "All notes", power: "Power chords", roots: "Root notes" };

  const percent = (score) => (score === null || score === undefined ? "New" : `${Math.round(score)}%`);
  const speed = (pct) => (pct === 100 ? "full speed" : `${pct}% speed`);

  // A best score can come from an easier run, so it always says how it was played.
  // Empty for a run at full speed with every note.
  function easier(part) {
    if (part.best_hit_pct === null || part.best_hit_pct === undefined) return "";
    const how = [];
    if (part.best_speed_pct !== 100) how.push(`at ${part.best_speed_pct}% speed`);
    if (part.best_chord_mode && part.best_chord_mode !== "as_played") {
      how.push(CHORDS[part.best_chord_mode].toLowerCase());
    }
    return how.join(", ");
  }

  // "Today, 4:10 PM", "Monday, 4:10 PM" or "Dec 9"
  function when(isoTime, withTime = true) {
    const then = new Date(isoTime);
    const midnight = (date) => new Date(date.getFullYear(), date.getMonth(), date.getDate());
    const days = Math.round((midnight(new Date()) - midnight(then)) / 86400000);
    if (days > 6 || days < 0) return then.toLocaleDateString("en-US", { month: "short", day: "numeric" });
    const day = days === 0 ? "Today" : days === 1 ? "Yesterday" : then.toLocaleDateString("en-US", { weekday: "long" });
    if (!withTime) return day;
    return `${day}, ${then.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" })}`;
  }

  const count = (n, thing) => `${n} ${thing}${n === 1 ? "" : "s"}`;

  // A place from Python: just what practice needs to open it
  const isSamePlace = (a, b) => Math.abs(a.start_s - b.start_s) < 0.001 && Math.abs(a.end_s - b.end_s) < 0.001;

  return { colorOf, CHORDS, percent, speed, easier, when, count, isSamePlace };
})();
