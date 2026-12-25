// =====================================================================
// prep.js: what a song that isn't ready yet shows when you open it:
// its prep steps as a flowchart, and Try again if it stopped.
// =====================================================================

const Prep = (() => {
  // Half prepped, but not by this window: most likely the app was closed too early.
  const isLeftOver = (song) => song.status === "prepping" && song.in_hand === false;

  function note(song) {
    if (song.status === "failed") return song.error || "Song prep failed. See prep.log in the song's folder.";
    if (isLeftOver(song)) return "Prep was started earlier. If Apollo was closed before it finished, start it again.";
    return "You can leave this screen. Prep keeps going in the background.";
  }

  // Fill the opened screen for one song
  function render(inner, song) {
    const p = document.createElement("p");
    p.className = "opened-note";
    p.textContent = note(song);
    inner.append(flowchart(song.steps), p);
    if (song.status === "failed" || isLeftOver(song)) inner.append(retryButton(song));
  }

  function retryButton(song) {
    const b = document.createElement("button");
    b.className = "btn btn-primary";
    b.textContent = "Try again";
    b.addEventListener("click", async () => {
      b.disabled = true;
      try {
        await Bridge.call("retry_prep", song.id);
        App.toast(`Prepping “${song.title}” again.`);
      } catch (err) {
        App.toast("Could not start prep: " + err.message, true);
      }
      Places.back();
      Home.refresh();
    });
    return b;
  }

  // The prep steps as a small flowchart: File → Split → Notes → Tab
  function flowchart(steps) {
    const flow = document.createElement("div");
    flow.className = "flow";
    const words = { done: "Done", running: "Working…", failed: "Failed", pending: "Waiting" };
    steps.forEach((step, i) => {
      if (i > 0) {
        const wire = document.createElement("span");
        wire.className = "flow-wire" + (steps[i - 1].state === "done" ? " done" : "");
        flow.append(wire);
      }
      const node = document.createElement("div");
      node.className = "flow-node " + step.state;
      node.textContent = step.name;
      const small = document.createElement("small");
      small.textContent = words[step.state] || step.state;
      node.append(small);
      flow.append(node);
    });
    return flow;
  }

  return { render, flowchart };
})();
