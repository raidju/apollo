// =====================================================================
// results.js: how practice went, on top of the song it was.
// Python picks the run to show and grades it (session.py, results()).
// =====================================================================

const Results = (() => {
  const { make, button, keyed, kbd } = Dom;
  const { percent, count } = Words;

  const CLOSE_MS = 25;         // nobody can hear a timing error this small
  const MOST_BLOCKS = 90;        // a long run gets one block for a few notes

  // How a grade is drawn: "" on time, "early", "late" or "missed"
  const MARKS = { perfect: "", good: "", early: "early", late: "late", wrong_pitch: "missed", miss: "missed" };

  // result: { best: results() from Python, status: the last practice status, name, notes, place, fromPlan, fresh }
  function draw(result) {
    const { run, best_before_pct: before } = result.best;
    const played = result.notes.filter((n) => n.id in result.best.grades);
    const marks = played.map((n) => MARKS[result.best.grades[n.id]]);
    const spot = result.status.trouble_spot;
    const hard = played.map((n) => Boolean(spot) && n.start_s >= spot.start_s && n.start_s < spot.end_s);
    const hit = marks.filter((m) => m !== "missed").length;
    const words = make("div", "result-words", [
      make("b", "", bestText(run, before)), make("p", "", [`${hit} of ${count(marks.length, "note")}`, timing(run.usual_timing_error_ms)].filter(Boolean).join(", ")),
    ]);
    const box = make("section", "results", [
      make("div", "result-top", [make("div", "result-score", percent(run.hit_pct)), words]),
      noteChart(marks, hard), fresh(result.fresh),
    ]);
    box.setAttribute("aria-label", "Your results");
    return box;
  }

  function bestText(run, before) {
    if (!run.finished) return "Stopped early, not counted as a best score";
    if (run.waited) return "Paused along the way, not counted as a best score";
    const up = Math.round(run.hit_pct) - Math.round(before);
    if (before === null) return "First score";
    if (up > 0) return `New best score, up ${count(up, "point")}`;
    return up === 0 ? "Same as your best score" : `Best score ${percent(before)}`;
  }

  function timing(offMs) {
    if (offMs === null) return "";
    return Math.abs(offMs) < CLOSE_MS ? "on time" : `usually slightly ${offMs < 0 ? "early" : "late"}`;
  }

  // One block for each note, or for a few notes when there are many. hard says which
  // notes are in the hardest section, which is lit up.
  function noteChart(marks, hard) {
    const each = Math.ceil(marks.length / MOST_BLOCKS);
    const total = (mark, some = marks) => some.filter((m) => m === mark).length;
    const blocks = make("div", "run-notes");
    const isHard = hard.includes(true);
    if (isHard) {
      const count = Math.ceil(marks.length / each);
      const [from, to] = [Math.floor(hard.indexOf(true) / each), Math.floor(hard.lastIndexOf(true) / each) + 1];
      const lit = make("span", "hardest");
      lit.style.left = `calc((100% + var(--gap)) * ${from / count})`;
      lit.style.width = `calc((100% + var(--gap)) * ${(to - from) / count} - var(--gap))`;
      blocks.append(lit);
    }
    for (let i = 0; i < marks.length; i += each) {
      const some = marks.slice(i, i + each);
      const usual = ["early", "late"].find((mark) => total(mark, some) * 2 > some.length) || "";
      blocks.append(make("i", total("missed", some) * 3 >= some.length ? "missed" : usual));
    }
    const names = make("div", "run-names", [make("span", "", "Early"), make("span", "", "On time"), make("span", "", "Late")]);
    const key = make("div", "run-key", [
      isHard ? make("span", "", [make("i", "hardest"), "Hardest section"]) : null,
      total("missed") ? make("span", "", [make("i"), "Missed"]) : null, each > 1 ? make("span", "", `One block is ${each} notes`) : null,
    ]);
    const chart = make("div", "", [make("div", "run", [names, blocks]), key]);
    chart.setAttribute("role", "img");
    chart.setAttribute("aria-label", `${total("")} on time, ${total("early")} early, ${total("late")} late, ${total("missed")} missed`);
    return chart;
  }

  // What to do next. The main button is at the end, where Play is on the song.
  function actions(song, result, playAgain, done) {
    const { status } = result;
    const row = make("div", "result-actions", button("btn-glass last", "Done", done));
    const takeId = result.best.run.take_id;
    if (takeId !== null) row.append(button("btn-glass", "Listen back", () => Listen.open(song, takeId)));
    if (status.trouble_spot) {
      row.append(keyed(button("btn-glass", "Loop the hardest section",
        (b) => Practice.start(song, result.part, b, { fromPlan: result.fromPlan, loop: status.trouble_spot })), "loop hardest"));
    }
    const faster = status.faster_speed_pct;
    if (faster) row.append(button("btn-glass", `Try at ${faster}%`, () => playAgain({ speed_pct: faster })));
    const next = result.fromPlan && Home.nextInPlan(song.id, result.place);
    if (next) {
      const go = button("btn-glass next-plan", `Next: ${next.song.title}, ${next.place.name}`, (b) => Practice.start(next.song, next.place, b, { fromPlan: true }));
      go.title = go.textContent;
      row.append(go);
    }
    row.append(button("btn-glass main", ["Play again ", kbd("Space")], () => playAgain()));
    return row;
  }

  // A new achievement is one quiet line, never while someone plays
  function fresh(achievement) {
    if (!achievement) return null;
    const line = make("p", "fresh", [make("b", "", achievement.name), make("span", "", `${achievement.launch_name} launch unlocked`)]);
    line.append(button("btn-glass small", "Use it now", async (b) => {
      const saved = await Launch.choose(achievement.launch);
      if (saved.error) return App.toast(saved.error, true);
      b.remove();
      App.toast(`${achievement.launch_name} is now your launch.`);
    }));
    if (achievement.others) line.append(make("span", "", `${achievement.others} more in Achievements`));
    return line;
  }

  return { draw, actions };
})();
