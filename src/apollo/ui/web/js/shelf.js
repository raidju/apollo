// =====================================================================
// shelf.js: the home screen. Your songs as sleeves, "Add a song" first.
// Asks Python for the songs, and asks again every second while any song
// is still prepping so its status line keeps moving.
// =====================================================================

const Shelf = (() => {
  const grid = document.getElementById("sleeves");
  const POLL_MS = 1000;
  let songs = null;   // null until the first list arrives
  let pollTimer = null;

  async function refresh() {
    clearTimeout(pollTimer);
    let latest = songs;
    let failed = false;
    try {
      latest = await Bridge.call("list_songs");
    } catch {
      failed = true;   // keep what is on screen, and ask again
    }
    // Drawing again only when something changed keeps clicks and keyboard focus.
    if (songs === null || JSON.stringify(latest) !== JSON.stringify(songs)) {
      songs = latest || [];
      draw();
    }
    const anyPrepping = songs.some((s) => s.status === "prepping");
    Background.setActivity({ prepping: anyPrepping });
    clearTimeout(pollTimer);
    if (anyPrepping || failed) pollTimer = setTimeout(refresh, POLL_MS);
  }

  function draw() {
    const focused = [...grid.children].indexOf(document.activeElement);
    grid.replaceChildren(addSleeve(), ...songs.map(songSleeve));
    if (focused >= 0 && grid.children[focused]) grid.children[focused].focus();
  }

  function addSleeve() {
    const b = sleeve("add", "+", "Add a song", "MP3, WAV or video");
    b.addEventListener("click", addSong);
    return b;
  }

  function songSleeve(song) {
    const b = sleeve(song.status, "", song.title, song.status_text);
    b.style.setProperty("--hue", song.hue);
    b.addEventListener("click", () => openSong(song, b.querySelector(".cover")));
    return b;
  }

  // One sleeve: a cover, a title and a status line. Text is set with
  // textContent so a song title can never inject HTML.
  function sleeve(kind, coverText, title, status) {
    const b = document.createElement("button");
    b.className = "sleeve " + kind;
    const cover = document.createElement("span");
    cover.className = "cover";
    cover.textContent = coverText;
    const name = document.createElement("span");
    name.textContent = title;
    const small = document.createElement("small");
    small.textContent = status;
    b.append(cover, name, small);
    b.addEventListener("pointerenter", () => Background.setActivity({ hover: true }));
    b.addEventListener("pointerleave", () => Background.setActivity({ hover: false }));
    return b;
  }

  async function addSong() {
    try {
      const result = await Bridge.call("import_song");
      if (result && result.planned) return App.toast(result.planned);
      if (result && result.status === "ready") App.toast(`“${result.title}” is already on your shelf.`);
      else if (result) App.toast(`Added “${result.title}”. Prepping has started.`);
      refresh();
    } catch (err) {
      App.toast("Could not add that file: " + err.message, true);
    }
  }

  function openSong(song, coverEl) {
    Places.open(coverEl, {
      kicker: "Workbench",
      title: song.title,
      hue: song.hue,
      render: (inner) => {
        inner.append(flowchart(song.steps));
        const note = document.createElement("p");
        note.className = "opened-note";
        note.textContent = openedNote(song);
        inner.append(note);
        if (song.status === "failed" || isLeftOver(song)) inner.append(retryButton(song));
      },
    });
  }

  // Half prepped, but not by this window: most likely the app was closed too early.
  const isLeftOver = (song) => song.status === "prepping" && song.in_hand === false;

  function openedNote(song) {
    if (song.status === "ready") return "The tab, sections and lessons arrive here in the Jan 4 to 10 build.";
    if (song.status === "failed") return song.error || "Song prep failed. See prep.log in the song's folder.";
    if (isLeftOver(song)) return "Prep was started earlier. If Apollo was closed before it finished, start it again.";
    return "You can leave this screen. Prep keeps going in the background.";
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
      refresh();
    });
    return b;
  }

  // Warm up the launch zoom while the start cover is still up (see places.js)
  function rehearseZoom() {
    const states = ["done", "running", "failed", "pending"];
    const steps = states.map((state) => ({ name: "File", state }));
    const source = grid.querySelector(".cover") || grid;
    return Places.rehearse(source, (inner) => inner.append(flowchart(steps)));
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

  return { refresh, rehearseZoom };
})();
