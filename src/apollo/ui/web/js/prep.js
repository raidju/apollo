// =====================================================================
// prep.js: what an open song shows while Apollo gets it ready, or when
// that stopped: one column for each step. The four steps come from library.py.
// =====================================================================

const Prep = (() => {
  const { make, button, keyed, confirmed } = Dom;

  // library.py's short names, in words a player would use
  const STEPS = { File: "Copying your file", Split: "Separating the guitar", Notes: "Finding the notes", Tab: "Writing the tab" };
  const STATES = { done: "Done", running: "In progress", failed: "Stopped", pending: "" };

  // Half done, but not by this window: most likely the app was closed too early
  const isLeftOver = (song) => song.status === "prepping" && song.in_hand === false;

  function problem(song) {
    if (isLeftOver(song)) return "Apollo stopped before this song was ready.";
    return song.error || "Apollo could not finish preparing this song.";
  }

  const isStuck = (song) => song.status === "failed" || isLeftOver(song);

  function draw(song) {
    const steps = make("ol", "columns", song.steps.map((step) => {
      const li = make("li", `column step ${step.state}`, [make("i"), make("b", "", STEPS[step.name] || step.name), make("span", "", STATES[step.state])]);
      li.style.setProperty("--p", { done: 100, running: song.step_pct || 0 }[step.state] || 0);
      return li;
    }));
    return make("div", "stands", [isStuck(song) ? make("p", "lead", problem(song)) : null, steps]);
  }

  function foot(song) {
    if (isStuck(song)) return [make("div", "foot-name", make("h3", "", "This song could not be prepared")), keyed(button("btn-glass main", "Try again", (b) => retry(song, b)), "retry")];
    const at = song.steps.findIndex((step) => step.state === "running");
    const track = make("div", "track", make("i"));
    track.style.setProperty("--p", song.percent);
    track.setAttribute("role", "progressbar");
    track.setAttribute("aria-label", "Preparing this song");
    track.setAttribute("aria-valuenow", Math.round(song.percent));
    const about = make("div", "foot-name", [make("h3", "", at < 0 ? "Preparing" : `Step ${at + 1} of ${song.steps.length}`), make("p", "", timeLeft(song))]);
    return [about, track, guitarButton()];
  }

  // Python measures it once the first piece of the song is separated
  function timeLeft(song) {
    if (song.left_s === null || song.left_s === undefined) return "";
    if (song.left_s < 50) return "Less than a minute left";
    const minutes = Math.max(1, Math.round(song.left_s / 60));
    return `About ${minutes} min left`;
  }

  // The wait is a good time for this. It is gone once the guitar is set up.
  function guitarButton() {
    if (App.settings().guitar_asked !== false) return null;
    return keyed(button("btn-glass", "Set up your guitar", () => Setup.open()), "guitar");
  }

  async function retry(song, b) {
    b.disabled = true;
    const answer = await Bridge.call("retry_prep", song.id).catch((err) => ({ error: err.message }));
    if (answer?.error && !answer.id) App.toast("Could not try again: " + answer.error, true);
    await Home.refresh();
    SongScreen.reload();
  }

  // Takes the song and everything made from it off this computer
  function removeButton(song) {
    return confirmed("btn-glass", "Remove this song", "Remove it with its scores and recordings?", async () => {
      const answer = await Bridge.call("remove_song", song.id).catch((err) => ({ error: err.message }));
      if (answer?.error) return App.toast(answer.error, true);
      Places.back();
      App.toast(`Removed “${song.title}”.`);
    });
  }

  return { draw, foot, timeLeft, guitarButton, removeButton };
})();
