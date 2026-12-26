// =====================================================================
// prep.js: what an open song shows while Apollo gets it ready, or when
// that stopped. The four steps come from library.py.
// =====================================================================

const Prep = (() => {
  const { make, button, confirmed } = Dom;

  // library.py's short names, in words a player would use
  const STEPS = { File: "Copying your file", Split: "Pulling out the guitar", Notes: "Listening for the notes", Tab: "Writing the tab" };
  const STATES = { done: "Done", running: "Working on it", failed: "Stopped here", pending: "" };

  // Half done, but not by this window: most likely the app was closed too early
  const isLeftOver = (song) => song.status === "prepping" && song.in_hand === false;

  function note(song) {
    if (song.status === "failed") return song.error || "Something went wrong while Apollo was getting this song ready.";
    if (isLeftOver(song)) return "Apollo was closed before this song was ready. Start it again to finish it.";
    return "You can keep playing your other songs while this one gets ready.";
  }

  function draw(song) {
    const isStuck = song.status === "failed" || isLeftOver(song);
    const bar = make("div", "track prep-track", make("i"));
    bar.style.setProperty("--p", song.percent);
    bar.setAttribute("role", "progressbar");
    bar.setAttribute("aria-label", "Getting this song ready");
    bar.setAttribute("aria-valuenow", song.percent);
    const steps = make("ol", "prep-steps", song.steps.map((step) => {
      const mark = make("i", "", { done: "✓", failed: "!" }[step.state] || "");
      mark.setAttribute("aria-hidden", "true");
      return make("li", step.state, [mark, make("span", "", STEPS[step.name] || step.name), make("b", "", STATES[step.state])]);
    }));
    return [
      make("p", "lead", note(song)), bar, steps,
      make("p", "quiet push-down", "Use music you own or have permission to use."),
      make("div", "row", [isStuck ? button("btn-glass main", "Try again", (b) => retry(song, b)) : null, removeButton(song)]),
    ];
  }

  async function retry(song, b) {
    b.disabled = true;
    const answer = await Bridge.call("retry_prep", song.id).catch((err) => ({ error: err.message }));
    if (answer?.error && !answer.id) App.toast("Could not start again: " + answer.error, true);
    await Home.refresh();
    SongScreen.reload();
  }

  // Takes the song and everything made from it off this computer
  function removeButton(song) {
    return confirmed("btn-glass", "Remove this song", "Remove it, with its scores and recordings?", async () => {
      const answer = await Bridge.call("remove_song", song.id).catch((err) => ({ error: err.message }));
      if (answer?.error) return App.toast(answer.error, true);
      Places.back();
      App.toast(`Removed “${song.title}”.`);
    });
  }

  return { draw, removeButton };
})();
