// =====================================================================
// results.js: how practice went, on top of the song it was.
// Python picks the run to show and grades it (session.py, results()).
// =====================================================================

const Results = (() => {
  const { make, button, kbd } = Dom;
  const { percent, count } = Words;

  const CLOSE_MS = 25;         // nobody can hear a timing error this small
  const METER_MS = 150;        // the ends of the early and late meter
  const MOST_BARS = 90;        // a long run gets one bar for a few notes

  // How a grade is drawn: "" on time, "off" early or late, "missed"
  const MARKS = { perfect: "", good: "", early: "off", late: "off", wrong_pitch: "missed", miss: "missed" };

  // result: { best: results() from Python, status: the last practice status, place, fromPlan, fresh }
  function draw(song, result, { playAgain, done }) {
    const { run, best_before_pct: before } = result.best;
    const marks = result.notes.filter((n) => n.id in result.best.grades).map((n) => MARKS[result.best.grades[n.id]]);
    const hit = marks.filter((m) => m !== "missed").length;

    const words = make("div", "result-words", [
      make("p", "", `${result.name} at ${Words.speed(run.speed_pct)}`),
      make("p", "", bestText(run, before)),
      make("p", "", `You hit ${hit} of ${count(marks.length, "note")}.`),
    ]);
    const box = make("section", "results", [
      make("div", "result-score", percent(run.hit_pct)), words, timing(run.usual_timing_error_ms),
      noteBars(marks), key(marks), actions(song, result, playAgain, done), fresh(result.fresh),
    ]);
    box.setAttribute("aria-label", "Your results");
    return box;
  }

  function bestText(run, before) {
    if (!run.finished) return "You stopped early, so this doesn’t count as a best score.";
    if (run.waited) return "The song paused along the way, so this doesn’t count as a best score.";
    const up = Math.round(run.hit_pct) - Math.round(before);
    if (before === null) return "This is your first score.";
    if (up > 0) return `New best score, up ${count(up, "point")}.`;
    return up === 0 ? "This matches your best score." : `Your best score is ${percent(before)}.`;
  }

  function timing(offMs) {
    if (offMs === null) return make("div");
    const at = Math.max(-1, Math.min(1, offMs / METER_MS));
    const text = Math.abs(offMs) < CLOSE_MS ? "On time" : `Slightly ${offMs < 0 ? "early" : "late"} on average`;
    const mark = make("i");
    mark.style.left = `${50 + 50 * at}%`;
    const meter = make("div", "timing-meter", mark);
    meter.setAttribute("aria-hidden", "true");
    return make("div", "result-timing", [make("span", "", text), meter, make("div", "meter-ends", [make("span", "", "Early"), make("span", "", "Late")])]);
  }

  // One bar for each note, or for a few notes when there are many
  function noteBars(marks) {
    const each = Math.ceil(marks.length / MOST_BARS);
    const bars = make("div", "note-bars");
    for (let i = 0; i < marks.length; i += each) {
      const some = marks.slice(i, i + each);
      const missed = some.filter((m) => m === "missed").length;
      const off = some.filter((m) => m === "off").length;
      bars.append(make("i", missed * 3 >= some.length ? "missed" : off * 2 > some.length ? "off" : ""));
    }
    bars.setAttribute("role", "img");
    const missed = marks.filter((m) => m === "missed").length;
    const off = marks.filter((m) => m === "off").length;
    bars.setAttribute("aria-label", `${marks.length - missed - off} on time, ${off} early or late, ${missed} missed`);
    return bars;
  }

  function key(marks) {
    const sign = (mark, text) => make("span", "", [make("i", mark), text]);
    const each = Math.ceil(marks.length / MOST_BARS);
    const box = make("div", "bar-key", [
      sign("", "On time"), sign("off", "Early or late"), sign("missed", "Missed"),
      each > 1 ? make("span", "", `One bar is ${each} notes`) : null,
    ]);
    box.setAttribute("aria-hidden", "true");
    return box;
  }

  function actions(song, result, playAgain, done) {
    const { status } = result;
    const row = make("div", "result-actions", button("btn-glass main", ["Play again ", kbd("Space")], () => playAgain()));
    const faster = status.faster_speed_pct;
    if (faster) row.append(button("btn-glass", `Try at ${faster}%`, () => playAgain({ speed_pct: faster })));
    if (status.trouble_spot) {
      row.append(button("btn-glass", "Loop the hardest section", () => playAgain({ ...status.trouble_spot, name: "The hardest section" })));
    }
    const next = result.fromPlan && Home.nextInPlan(song.id, result.place);
    if (next) {
      row.append(button("btn-glass", `Next in your plan: ${next.song.title}, ${next.place.name}`,
        (b) => Practice.start(next.song, next.place, b, { fromPlan: true })));
    }
    const takeId = result.best.run.take_id;
    if (takeId !== null) row.append(button("btn-glass", "Listen back", () => Listen.open(song, takeId)));
    row.append(button("btn-glass last", "Done", done));
    return row;
  }

  // A new achievement is one quiet line, never while someone plays
  function fresh(achievement) {
    if (!achievement) return null;
    const line = make("p", "fresh", [make("b", "", achievement.name), ` ${achievement.launch_name} is unlocked. `]);
    line.append(button("btn-glass small", "Use this launch", async (b) => {
      const saved = await Launch.choose(achievement.launch);
      if (saved.error) return App.toast(saved.error, true);
      b.remove();
      App.toast(`${achievement.launch_name} is now your launch.`);
    }));
    if (achievement.others) line.append(` And ${achievement.others} more, under Achievements.`);
    return line;
  }

  return { draw };
})();
