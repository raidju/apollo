// =====================================================================
// practice.js: the practice stage. The song's tab runs across the whole
// window, with the pieces of the part and the controls below it.
//
//   Practice.start(song, place, source, { fromPlan, chordMode, loop })
//
// place is what Python gives for a part: its times, speed and chords. null
// is the whole song. loop is a few seconds of it to loop right away. session.py does the practicing; this asks it how it is
// going a few times a second, and glides the tab in between.
//
//   Space play or pause   R restart   left arrow go back
//   S slow down           Esc finish      H hear it with the real guitar
//   L loop the hardest section, or else this piece, and go back to the whole part
// =====================================================================

const Practice = (() => {
  const $ = (id) => document.getElementById(id);
  const { make, button, named, kbd } = Dom;
  const { percent } = Words;

  const stage = $("practice");
  const POLL_MS = 80;
  const JUMP_S = 0.35;         // further off than this, the tab glides back instead of catching up
  const GLIDE_MS = 380;
  const QUIET_LOAD_MS = 700;   // loading shorter than this isn't worth a message
  const HEARD_MS = 2500;       // "Guitar detected" stays this long after a hit
  const ASK_MS = 6000;         // how long the offer to slow down stays on the tab

  let run = null;              // everything about the practice that is open, or null

  // ---------------- Opening ----------------

  async function start(song, place, source, { fromPlan = false, chordMode = null, loop: stretch = null } = {}) {
    if (run) return;
    if (Setup.askFirst((b) => start(song, place, b, { fromPlan, chordMode, loop: stretch }))) return;
    const me = run = {
      song, fromPlan,
      place: place || { name: "Whole song" },
      options: {}, notes: [], status: null, time_s: 0, glide: null, frameAt: performance.now(),
      heardAt: -HEARD_MS, hits: 0, loadingSince: performance.now(), isEnding: false,
    };
    for (const name of ["start_s", "end_s", "speed_pct", "chord_mode"]) {
      if (place && place[name] !== undefined) me.options[name] = place[name];
    }
    if (chordMode) me.options.chord_mode = chordMode;
    if (stretch) me.options.stretch = { start_s: stretch.start_s, end_s: stretch.end_s };

    const chart = Bridge.call("get_chart", song.id, me.options.chord_mode || "as_played").catch((err) => ({ error: err.message }));
    await Places.launch(source, { title: song.title, color: Words.colorOf(song) }, () => showStage(me));
    const { error, chart: tab, retune } = await chart;
    if (run !== me || me.isEnding) return;
    if (error) return showProblem(error);
    me.notes = tab.notes;
    me.chart = tab;
    me.retune = retune;
    drawScore();
    const { notes, options } = me;
    const opened = options.stretch || (options.start_s === undefined ? { start_s: 0, end_s: notes.length ? notes.at(-1).end_s + 1 : 1 } : options);
    me.time_s = opened.start_s - 1;
    openTab(opened);
    if (!(await askAboutRecording(me))) return;
    begin(me, () => Bridge.call("practice_open", song.id, me.options));
  }

  function showStage(me) {
    if (run !== me) return;
    stage.style.setProperty("--c", Words.colorOf(me.song));
    drawName(Boolean(me.options.stretch));
    $("pieces").replaceChildren();
    $("recordingSign").hidden = true;
    $("slowOffer").hidden = true;
    $("slowAsk").hidden = true;
    showWait(null);
    drawScore();
    drawControls();
    stage.classList.add("show");
    stage.focus({ preventScroll: true });
    requestAnimationFrame(frame);
  }

  function drawName(isLoop) {
    const { song, place } = run;
    $("practiceTitle").textContent = `${song.title}, ${isLoop ? `a loop in ${place.name}` : place.name}`;
    $("practiceTitle").title = $("practiceTitle").textContent;
  }

  function openTab({ start_s, end_s }) {
    Tab.open(run.chart, { start_s, end_s }, {
      onDragStart: () => isMoving(run?.status) && act("pause"),
      onDrag: (from_s, to_s, time_s) => {
        if (!run?.status) return false;
        run.time_s = time_s;                 // the drag can have moved the tab along
        run.glide = null;
        loop(from_s, to_s);
        return true;
      },
    });
  }

  const isMoving = (status) => status?.state === "playing" || status?.state === "hearing";

  // Asked once, before the first practice ever. Gives back false if the player left instead.
  async function askAboutRecording(me) {
    const settings = await Bridge.call("get_settings").catch(() => ({}));
    if (run !== me || me.isEnding) return false;
    me.slowDownShown = Boolean(settings.slow_down_offered);
    if (settings.recording_asked !== false) return true;
    return new Promise((resolve) => {
      const answer = (yes) => async () => {
        await Bridge.call("save_settings", { record_practice: yes }).catch(() => {});
        me.leaveQuestion = null;
        showWait(null);
        stage.focus({ preventScroll: true });
        resolve(run === me);
      };
      me.leaveQuestion = () => resolve(false);
      const yes = button("btn-glass main", "Record", answer(true));
      showWait("record", "Record your practice?",
        "Your last 5 runs of each song are kept on this computer. The microphone can also pick up other people in the room.",
        [yes, button("btn-glass", "Don’t record", answer(false))]);
      yes.focus({ preventScroll: true });
    });
  }

  async function begin(me, ask) {
    if (run !== me || me.isEnding) return;
    me.loadingSince = performance.now();
    me.opening = ask().catch((err) => ({ error: err.message }));   // finish() waits for it
    const status = await me.opening;
    if (run !== me || me.isEnding) return;
    if (!status || (status.error && !status.state)) return showProblem(status?.error || "Practice could not start.");
    me.status = null;
    me.hits = 0;
    take(status);
    clearTimeout(me.timer);
    me.timer = setTimeout(poll, POLL_MS);
  }

  // ---------------- Following practice ----------------

  async function poll() {
    const me = run;
    if (!me || me.isEnding) return;
    const status = await Bridge.call("practice_status").catch(() => null);
    if (run !== me || me.isEnding) return;
    if (status) take(status);
    me.timer = setTimeout(poll, POLL_MS);
  }

  function take(status) {
    const before = run.status;
    run.status = status;
    const isLoading = status.state === "loading" || status.getting_ready;
    if (!isLoading) run.loadingSince = null;
    else run.loadingSince ??= performance.now();

    // The song's time comes in small steps, so the tab glides. It jumps back after a wait or a loop.
    if (status.state !== "loading" && Math.abs(status.song_time_s - run.time_s) > JUMP_S) {
      run.glide = { from: run.time_s, at: performance.now() };
    }
    const hits = Object.values(status.grades).filter((g) => g !== "miss" && g !== "wrong_pitch").length;
    if (hits > run.hits) run.heardAt = performance.now();
    run.hits = hits;

    if (before?.runs.length !== status.runs.length || before?.faster_speed_pct !== status.faster_speed_pct) drawScore();
    if (before?.speed_pct !== status.speed_pct || before?.state !== status.state
      || before?.trouble_spot?.start_s !== status.trouble_spot?.start_s) drawControls();
    drawPieces(status, before);
    offerSlower(status);
    $("recordingSign").hidden = !status.recording || status.state === "hearing";
    for (const name of ["save_problem", "hear_problem"]) {
      if (status[name] && status[name] !== before?.[name]) App.toast(status[name], true);
    }
    if (status.error) return showProblem(status.error);
    drawWait(status);
    const heard = performance.now() - run.heardAt < HEARD_MS;
    const words = { waiting: "Listening for your guitar", hearing: "Playing the song’s guitar", playing: heard ? "Guitar detected" : "" };
    if (status.no_input && status.state !== "hearing") words[status.state] = "No guitar or mic, so nothing is scored";
    setText($("hearing"), words[status.state] || "");
  }

  function setText(element, text) {
    if (element.textContent !== text) element.textContent = text;
  }

  function frame(now) {
    if (!run) return;
    const dt = Math.min(0.1, (now - run.frameAt) / 1000);
    run.frameAt = now;
    const { status } = run;
    if (status && run.chart) {
      if (run.glide) {
        const at = Math.min(1, (now - run.glide.at) / GLIDE_MS);
        const eased = 1 - (1 - at) ** 3;
        run.time_s = run.glide.from + (status.song_time_s - run.glide.from) * eased;
        if (at === 1) run.glide = null;
      } else if (isMoving(status)) {
        run.time_s += dt * (status.speed_pct / 100);
        run.time_s += (status.song_time_s - run.time_s) * Math.min(1, dt * 4);   // stay with the sound
      }
    }
    if (run.chart) {
      Tab.draw({
        time_s: run.time_s, grades: status?.grades || {}, pieces: status?.pieces || [],
        next: new Set(status?.state === "waiting" ? status.next_note_ids : []),
      });
    }
    drawPlace(status);
    requestAnimationFrame(frame);
  }

  // The current piece fills up as the song goes through it
  function drawPlace(status) {
    const piece = status?.pieces[status.piece];
    const fill = piece && $("pieces").children[status.piece]?.querySelector("em");
    if (!fill) return;
    const at = (run.time_s - piece.start_s) / (piece.end_s - piece.start_s);
    fill.style.transform = `scaleX(${Math.max(0, Math.min(1, at)).toFixed(3)})`;
  }

  // ---------------- The message over the tab ----------------

  const WAITS = {
    first_note: "Play to start",
    stopped: "Waiting for you to play",
    missed: "Try this section again",
    slowed: "Slowed down for this section",
    by_hand: "Play to start",
  };

  function drawWait(status) {
    if (run.loadingSince !== null) {
      if (performance.now() - run.loadingSince < QUIET_LOAD_MS) return;
      const slowed = status.speed_pct !== 100;
      return showWait("loading", slowed ? `Loading at ${status.speed_pct}% speed` : "Loading");
    }
    if (status.state === "paused") return showWait("paused", "Paused", "Drag across the tab to loop a section");
    // Without hands-free it only waits for a moment, and then starts by itself
    if (status.state === "waiting" && status.hands_free) return showWait(status.reason, WAITS[status.reason] || WAITS.by_hand);
    showWait(null);
  }

  const BUSY = ["loading", "saving"];     // these show a turning ring

  // Only changes when the message does, so a screen reader says each one once.
  // It compares with what is on the screen, so an old message can never stay behind.
  function showWait(key, title, text = "", buttons = []) {
    const box = $("wait");
    const words = key ? `${key} ${title} ${text}` : "";
    if ((box.dataset.words || "") === words) return;
    box.dataset.words = words;
    box.hidden = !key;
    box.classList.toggle("busy", BUSY.includes(key));
    if (!key) return box.replaceChildren();
    box.replaceChildren(...[
      make("b", "", title), text ? make("span", "", text) : null, buttons.length ? make("div", "wait-buttons", buttons) : null,
    ].filter(Boolean));
  }

  function showProblem(message) {
    clearTimeout(run.timer);
    run.hasStopped = true;                 // only Close is left
    drawControls();
    $("recordingSign").hidden = true;
    $("slowAsk").hidden = true;
    setText($("hearing"), "");
    const close = button("btn-glass main", "Close", finish);
    showWait("problem", "Practice stopped", message, [close]);
    close.focus({ preventScroll: true });
  }

  // ---------------- The top: score and speed ----------------

  function drawScore() {
    const { status } = run;
    const box = $("score");
    const last = status?.runs.at(-1);
    const text = last ? `Loop ${status.runs.length}: ${percent(last.hit_pct)}` : run.retune || "";
    const buttons = [];
    if (status?.faster_speed_pct) {
      const faster = status.faster_speed_pct;
      buttons.push(button("btn-glass small", `Move up to ${faster}%`, () => { act("set_speed", faster); act("restart"); }));
    }
    box.replaceChildren(make("span", last ? "strong" : "", text), ...buttons);
  }

  // The offer comes once ever, on the tab, and the song plays on. Then it glides into the
  // Slow down button, which stays from then on.
  function offerSlower(status) {
    const b = $("slowOffer");
    const offered = status.slower_speed_pct;
    if (offered) run.slowDownShown = true;
    b.hidden = !run.slowDownShown;
    if (offered && !run.askTimer) {
      $("slowTo").textContent = `Slow down to ${offered}%? `;
      $("slowAsk").hidden = false;
      b.classList.add("not-yet");
      App.say(`Slow down to ${offered}%? Press S`);
      run.askTimer = setTimeout(settleOffer, ASK_MS);
    }
  }

  function settleOffer() {
    const [ask, b] = [$("slowAsk"), $("slowOffer")];
    clearTimeout(run?.askTimer);
    if (ask.hidden || ask.getAnimations().some((a) => a.id === "glide")) return;
    const [from, to] = [ask.getBoundingClientRect(), b.getBoundingClientRect()];
    const glide = ask.animate([
      { transform: "none" },
      { opacity: 1, offset: 0.7 },
      { transform: `translate(${to.left - from.left}px, ${to.top - from.top}px) scale(${to.width / from.width}, ${to.height / from.height})`, opacity: 0 },
    ], { id: "glide", duration: Background.reduceMotion.matches ? 0 : 650, easing: "cubic-bezier(0.6, 0, 0.15, 1)", fill: "forwards" });
    b.classList.remove("not-yet");
    glide.onfinish = () => {
      ask.hidden = true;
      glide.cancel();                        // or it would stay where it ended
    };
  }

  function slowDown() {
    const offered = run?.status?.slower_speed_pct;
    settleOffer();
    if (!offered) return act("slower");
    act("set_speed", offered);
    act("restart");
  }

  function drawControls() {
    const state = run.status?.state;
    const speed = run.status?.speed_pct ?? run.options.speed_pct ?? 100;
    const words = state === "paused" ? "Resume " : state === "waiting" || state === "hearing" ? "Start " : "Pause ";
    $("pauseBtn").replaceChildren(words, kbd("Space"));
    setText($("speed"), `${speed}%`);
    const isReady = Boolean(run.status) && !run.hasStopped;      // not while the recording question is up
    $("slowOffer").disabled = !isReady || speed <= 50;
    for (const id of ["pauseBtn", "restartBtn", "backBtn", "hearBtn"]) $(id).disabled = !isReady;
    $("hearBtn").replaceChildren(state === "hearing" ? "Stop " : "Hear it ", kbd("H"));
    const whole = run.options.start_s === undefined ? "Whole song " : "Whole part ";
    const { came_from: isLoop, trouble_spot: spot, pieces } = run.status || {};
    $("loopBtn").replaceChildren(isLoop ? whole : spot ? "Loop hardest " : "Loop piece ", kbd("L"));
    $("loopBtn").title = isLoop ? "" : spot ? "Loop the section you missed the most in" : "Loop the piece you are in";
    $("loopBtn").disabled = !isReady || (!isLoop && !spot && pieces.length < 2);
    $("slowerBtn").disabled = !isReady || speed <= 50;
    $("fasterBtn").disabled = !isReady || speed >= 100;
  }

  // ---------------- The pieces ----------------
  // One stop for Tab; the arrow keys move along them, and Enter loops one.

  function drawPieces(status, before) {
    const box = $("pieces");
    const { pieces, piece } = status;
    if (box.children.length !== pieces.length || before?.start_s !== status.start_s) {
      box.replaceChildren(...pieces.map((p, i) => {
        const b = button("piece", [make("span", "", String(i + 1)), make("i", "", "")], () => loop(p.start_s, p.end_s));
        b.append(make("em"));                    // how far the song is in this piece
        b.style.setProperty("--long", Math.max(0.5, p.end_s - p.start_s));
        b.title = "Loop this piece";
        b.tabIndex = i ? -1 : 0;
        return b;
      }));
      before = null;
    }
    pieces.forEach((p, i) => {
      if (before && before.pieces[i]?.state === p.state && (before.piece === i) === (piece === i)) return;
      const b = box.children[i];
      const isNow = i === piece;
      const word = { clean: "clean", missed: "missed some" }[p.state];
      b.className = `piece ${p.state}`;
      b.querySelector("i").textContent = { clean: "✓", missed: "×" }[p.state] || "";
      if (isNow) b.setAttribute("aria-current", "true");
      else b.removeAttribute("aria-current");
      named(b, `Piece ${i + 1} of ${pieces.length}${word ? `, ${word}` : ""}. Loop it`);
      if (isNow && !box.contains(document.activeElement)) b.scrollIntoView({ block: "nearest", inline: "nearest" });
    });
  }

  $("pieces").addEventListener("keydown", (e) => {
    const by = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    const all = [...$("pieces").children];
    const to = all[all.indexOf(document.activeElement) + by];
    if (!by || !to) return;
    document.activeElement.tabIndex = -1;
    to.tabIndex = 0;
    to.focus();
  });

  // ---------------- What the player does ----------------

  async function act(action, speed_pct = null) {
    const me = run;
    if (!me?.status || me.isEnding || me.hasStopped) return;
    const status = await Bridge.call("practice_do", action, speed_pct).catch((err) => ({ error: err.message }));
    if (run !== me || me.isEnding || !status) return;
    if (status.error && !status.state) return App.toast(status.error, true);
    take(status);
  }

  const playOrPause = () => act(run?.status?.state === "playing" ? "pause" : "play");

  // Loop a stretch, or go back to the whole part when there are no times
  function loop(from_s = null, to_s = null) {
    const me = run;
    if (!me?.status || me.isEnding || me.hasStopped) return;
    clearTimeout(me.timer);
    begin(me, () => Bridge.call("practice_loop", from_s, to_s)).then(() => {
      if (run !== me || !me.status) return;
      drawName(Boolean(me.status.came_from));
      drawControls();
      openTab(me.status);
    });
  }

  function loopOrGoBack() {
    const { came_from: isLoop, trouble_spot: spot, pieces, piece } = run?.status || {};
    if (isLoop) loop();
    else if (spot) loop(spot.start_s, spot.end_s);
    else if (pieces?.length > 1) loop(pieces[piece].start_s, pieces[piece].end_s);
  }

  // ---------------- Finishing ----------------

  async function finish() {
    const me = run;
    if (!me || me.isEnding) return;
    me.isEnding = true;
    clearTimeout(me.timer);
    me.leaveQuestion?.();
    let best = null;
    // Leaving while practice opens has to wait for it, or it would go on with nobody there
    const opened = await me.opening;
    let status = opened?.state ? opened : me.status;
    if (status) {
      const saving = setTimeout(() => showWait("saving", "Saving your results"), 300);
      status = (await Bridge.call("practice_do", "finish").catch(() => null)) || status;
      best = await Bridge.call("practice_results").catch(() => null);
      clearTimeout(saving);
    }
    const fresh = best ? await newAchievement().catch(() => null) : null;   // it shows up under Achievements later
    await Home.refresh();
    showWait(null);
    run = null;
    stage.classList.remove("show");
    Places.leaveStage();
    if (!best) {
      if (status) App.toast("No notes played, nothing saved");
      return SongScreen.open(me.song.id);
    }
    const { start_s, end_s, speed_pct, chord_mode } = best.run;
    // The best run can be from before or after a loop was picked
    const isLoop = !Words.isSamePlace(best.run, status.came_from || status);
    const isWhole = me.options.start_s === undefined && !isLoop;
    const name = isLoop ? `A loop in ${me.place.name}` : me.place.name;
    SongScreen.open(me.song.id, {
      best, status, fresh, name, notes: me.notes, fromPlan: me.fromPlan,
      part: { ...me.place, speed_pct, chord_mode },      // what a loop was picked from
      place: { name, speed_pct, chord_mode, ...(isWhole ? {} : { start_s, end_s }) },
    });
    App.say(`${name}: ${percent(best.run.hit_pct)}`);
  }

  // The newest one, with how many others are new. They have now been shown, so their
  // launches can be used right away.
  async function newAchievement() {
    const { achievements = [] } = (await Bridge.call("list_achievements").catch(() => null)) || {};
    const fresh = achievements.filter((a) => a.is_new);
    if (!fresh.length) return null;
    await Bridge.call("achievements_seen");
    Launch.use(await Bridge.call("get_settings"));
    return { ...fresh.at(-1), others: fresh.length - 1 };
  }

  // Keys on the practice stage. Gives back true when it used the key.
  function onKey(e) {
    const onButton = document.activeElement.matches("button");
    const letters = App.letterKeys();
    if (e.key === " " && !onButton) playOrPause();
    else if (e.key === "Escape") finish();
    else if (e.key === "ArrowLeft" && !$("pieces").contains(document.activeElement)) act("go_back");
    else if (letters && e.key.toLowerCase() === "r") act("restart");
    else if (letters && e.key.toLowerCase() === "s") slowDown();
    else if (letters && e.key.toLowerCase() === "h") act("hear");
    else if (letters && e.key.toLowerCase() === "l") loopOrGoBack();
    else return false;
    return true;
  }

  $("pauseBtn").addEventListener("click", playOrPause);
  $("restartBtn").addEventListener("click", () => act("restart"));
  $("backBtn").addEventListener("click", () => act("go_back"));
  $("finishBtn").addEventListener("click", finish);
  $("hearBtn").addEventListener("click", () => act("hear"));
  $("loopBtn").addEventListener("click", loopOrGoBack);
  $("slowOffer").addEventListener("click", slowDown);
  $("slowAsk").addEventListener("click", slowDown);
  $("slowerBtn").addEventListener("click", () => act("slower"));
  $("fasterBtn").addEventListener("click", () => act("faster"));

  return { start, finish, onKey, isOpen: () => run !== null };
})();
