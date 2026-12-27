// =====================================================================
// listen.js: listening back to a recording. The picked one as three rows of
// bars, and the list of recordings on the right.
// Python plays the sound (take_player.py); this shows where it is.
// =====================================================================

const Listen = (() => {
  const { make, button, named, keyed, kbd, choices, confirmed } = Dom;
  const { colorOf, percent, when } = Words;

  const POLL_MS = 100;
  const WAYS = [["full_song", "Full song and you"], ["just_me", "Just you"], ["band", "You and the band"]];
  const ROWS = [["band", "Band"], ["song_guitar", "Song’s guitar"], ["player", "You"]];

  let song = null;
  let take = null;             // the picked recording
  let bars = null;             // how loud each layer is, from listen_bars()
  let status = null;           // from listen_status(), or null until Play is pressed
  let way = "full_song";
  let volume = 100;
  let timer = null;
  let live = {};               // the elements that change while it plays

  function open(fromSong, takeId = null) {
    song = fromSong;
    take = song.takes.find((t) => t.take_id === takeId) || song.takes[0];
    status = bars = null;
    Places.show({
      id: "listen", title: song.title, color: colorOf(song), draw, foot, onSpace: playOrPause, onClose: stop,
      buttons: [button("btn-glass", "Back to the song", () => SongScreen.open(song.id))],
    });
    if (takeId === null || song.takes.some((t) => t.take_id === takeId)) loadBars();
    else refreshTakes(takeId);
  }

  // The recording was made just now, so the song we were given doesn't have it yet
  async function refreshTakes(takeId) {
    const latest = await Bridge.call("song", song.id).catch(() => null);
    if (!latest?.takes || !Places.isOpen("listen")) return;
    song = latest;
    take = song.takes.find((t) => t.take_id === takeId) || song.takes[0];
    Places.update();
    loadBars();
  }

  async function loadBars() {
    if (!take) return;
    const wanted = take;
    const answer = await Bridge.call("listen_bars", song.id, take.take_id).catch((err) => ({ error: err.message }));
    if (take !== wanted || !Places.isOpen("listen")) return;
    if (answer.error) return App.toast(answer.error, true);
    bars = answer;
    Places.update();
  }

  function stop() {
    clearTimeout(timer);
    if (status) Bridge.call("listen_close");
    status = null;
  }

  function pick(next) {
    if (next === take) return;
    stop();
    take = next;
    bars = null;
    Places.update();
    loadBars();
  }

  // ---------------- Drawing ----------------

  function draw() {
    if (!take) return make("p", "lead", "No recordings yet");
    const list = make("ul", "takes", song.takes.map(takeRow));
    list.setAttribute("aria-label", "Recordings");
    return make("div", "song-page", [
      player(),
      make("section", "song-side", [make("div", "song-head", make("h3", "", "Recordings")), list, make("p", "quiet", "Only the last 5 are kept, plus starred ones.")]),
    ]);
  }

  function takeRow(t) {
    const name = `${t.name}, ${percent(t.hit_pct)}`;
    const choose = keyed(button("take", [make("b", "", name), make("small", "", when(t.played_at))], () => pick(t)), `take ${t.take_id}`);
    choose.setAttribute("aria-pressed", t === take);
    const star = named(keyed(button("star", t.starred ? "★" : "☆", () => change("star_take", t, !t.starred)), `star ${t.take_id}`), `Keep ${name}, ${when(t.played_at)}`);
    star.setAttribute("aria-pressed", Boolean(t.starred));
    return make("li", "", [choose, star]);
  }

  function player() {
    live = { play: make("span"), line: make("i", "lane-line"), seek: seekBox() };
    const lanes = make("div", "lanes", [
      ...ROWS.map(([id, name]) => make("div", `lane ${id}`, [make("span", "", name), laneBars(bars?.[id])])),
      make("div", "lane-seek", [live.line, live.seek]),
    ]);
    showTime();
    const ways = choices("What you hear", WAYS, way, (value) => { way = value; if (status) act("listen_to", value); });
    const box = make("section", "song-main", [
      make("div", "song-head", [make("h3", "", `${take.name}, ${when(take.played_at)}`), ways]), lanes,
    ]);
    box.setAttribute("aria-label", "The picked recording");
    return box;
  }

  function foot() {
    if (!take) return null;
    const again = keyed(button("btn-glass", "Play this part again", (b) => Practice.start(song, {
      name: take.name, start_s: take.start_s, end_s: take.end_s, speed_pct: take.speed_pct, chord_mode: take.chord_mode,
    }, b)), "again");
    return [
      volumeBox(), confirmed("btn-glass", "Delete this recording", "Delete it permanently?", () => change("delete_take", take)), again,
      keyed(button("btn-glass main", [live.play, " ", kbd("Space")], playOrPause), "play"),
    ];
  }

  function laneBars(levels) {
    const box = make("div", "lane-bars", (levels || []).map((level) => {
      const bar = make("i");
      bar.style.height = `${Math.max(3, level * 100)}%`;
      return bar;
    }));
    box.setAttribute("aria-hidden", "true");
    return box;
  }

  // Lies over the bars without being seen, so they can be clicked, dragged or moved with the arrows
  function seekBox() {
    const box = keyed(range("Where in the recording", take.end_s - take.start_s, 0), "seek");
    box.step = 0.1;
    box.addEventListener("input", () => {
      if (status) act("seek", Number(box.value));
      else play(Number(box.value));
    });
    return box;
  }

  function volumeBox() {
    const box = keyed(range("Your volume", 100, volume), "volume");
    box.addEventListener("input", () => {
      volume = Number(box.value);
      if (status) act("volume", volume);
    });
    return make("label", "volume", ["Your volume", box]);
  }

  function range(name, max, value) {
    const box = make("input");
    box.type = "range";
    box.min = 0;
    box.max = max;
    box.value = value;
    box.setAttribute("aria-label", name);
    return box;
  }

  function showTime() {
    const isPlaying = status?.state === "playing" || status?.state === "loading";
    live.play.textContent = status?.state === "loading" ? "Preparing" : isPlaying ? "Pause" : "Play";
    const time = status?.time_s || 0;
    const length = status?.duration_s || take.end_s - take.start_s;
    live.line.style.left = `${(100 * time) / length}%`;
    live.seek.max = length;
    if (document.activeElement !== live.seek || isPlaying) live.seek.value = time;
    live.seek.setAttribute("aria-valuetext", `${Math.round(time)} of ${Math.round(length)} seconds`);
  }

  // ---------------- Playing ----------------

  async function play(from_s = 0) {
    const wanted = take;
    status = { state: "loading", time_s: from_s, duration_s: take.end_s - take.start_s };
    showTime();
    const answer = await Bridge.call("listen_open", song.id, take.take_id, way).catch((err) => ({ error: err.message }));
    if (take !== wanted || !Places.isOpen("listen")) return Bridge.call("listen_close");
    if (!answer?.state) {
      status = null;
      showTime();
      return App.toast(answer?.error || "Could not play it.", true);
    }
    if (volume !== 100) await Bridge.call("listen_do", "volume", volume);
    if (from_s) await Bridge.call("listen_do", "seek", from_s);
    poll();
  }

  function playOrPause() {
    if (!take) return;
    if (!status) return play();
    if (status.state === "finished") return act("seek", 0).then(() => act("play"));
    act(status.state === "playing" ? "pause" : "play");
  }

  async function act(action, value = null) {
    follow(await Bridge.call("listen_do", action, value).catch((err) => ({ error: err.message })));
  }

  async function poll() {
    clearTimeout(timer);
    if (!status || !Places.isOpen("listen")) return;
    follow(await Bridge.call("listen_status").catch(() => null));
    if (status) timer = setTimeout(poll, POLL_MS);
  }

  function follow(latest) {
    if (!latest || !status || !Places.isOpen("listen")) return;
    if (latest.error) {
      stop();
      showTime();
      return App.toast(latest.error, true);
    }
    status = latest;
    showTime();
  }

  // Star or delete one. Python gives back the song with its new list.
  async function change(call, t, ...more) {
    if (call === "delete_take") stop();
    const latest = await Bridge.call(call, song.id, t.take_id, ...more).catch((err) => ({ error: err.message }));
    if (!latest?.takes) return App.toast(latest?.error || "That change could not be saved.", true);
    const picked = take.take_id;
    song = latest;
    take = song.takes.find((other) => other.take_id === picked) || song.takes[0];
    if (take?.take_id !== picked) {
      bars = null;
      loadBars();
    }
    Places.update();
  }

  return { open };
})();
