// What test_window.py does in the real page, one function for each test.
// Buttons are found by their id or data-key, so the words on them can change.

const find = (selector) => document.querySelector(selector);
const key = (name) => `[data-key="${name}"]`;
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const python = (name, ...args) => Bridge.call(name, ...args);

// Wait until something is true, and give it back. GitHub's machines can be very slow
async function until(what, isTrue) {
  const giveUpAt = performance.now() + 45000;
  while (performance.now() < giveUpAt) {
    const value = await isTrue();
    if (value) return value;
    await wait(20);
  }
  throw new Error(`never happened: ${what}`);
}

const appears = (selector) => until(selector, () => find(`${selector}:not(:disabled)`));

function same(found, expected, what) {
  const [a, b] = [JSON.stringify(found), JSON.stringify(expected)];
  if (a !== b) throw new Error(`${what}: ${a}, but it should be ${b}`);
}

// Press a button the way a mouse does, which also moves the keyboard focus to it
async function click(selector) {
  const button = await appears(selector);
  button.focus();
  button.dispatchEvent(new MouseEvent("click", { bubbles: true, detail: 1 }));
}

// Gives back whether the page used the key, so the browser doesn't act on it as well
function press(name) {
  return !document.activeElement.dispatchEvent(new KeyboardEvent("keydown", { key: name, bubbles: true, cancelable: true }));
}

const isPlaying = async () => (await python("practice_status"))?.state === "playing";
async function practiceOpens() {
  await until("practice plays", isPlaying);
  await wait(200);                         // the page asks every 50 ms, so now it knows too
}
const practiceCloses = () => until("practice closes", () => !Practice.isOpen());

async function openSong() {
  await click(key("song riff"));
  await click(`#home ${key("open")}`);
  await appears(`#panel ${key("play 1")}`);
}

async function playSong() {
  await click(key("song riff"));
  await click(`#home ${key("play")}`);
}

const checks = {
  async every_screen_opens_and_closes() {
    for (const [button, screen] of [
      ["planBtn", "plan"], ["tunerBtn", "tuner"], ["achievementsBtn", "achievements"], ["settingsBtn", "settings"],
    ]) {
      await click(`#${button}`);
      await until(`${screen} opens`, () => Places.isOpen(screen) && find("#panel .panel-body").childElementCount);
      same(document.activeElement.id, "panelTitle", `the focus in ${screen}`);
      same(find(`#${button}`).getAttribute("aria-current"), "page", `the menu in ${screen}`);
      press("Escape");
      await until(`${screen} closes`, () => !Places.isOpen());
    }
    await openSong();
    press("Escape");
    same(Places.isOpen(), false, "the song is open");
  },

  // Both home menus open and play the same song
  async choosing_the_home_menu() {
    for (const [choice, isSide] of [["songs middle", false], ["songs left", true]]) {
      Appearance.open();
      await click(`#panel ${key(choice)}`);
      await until("it is saved", async () => (await python("get_settings")).big_songs === !isSide);
      await until("the menu changes", () => find("#home").classList.contains("side") === isSide);
      press("Escape");
      await openSong();
      press("Escape");
      await playSong();
      await practiceOpens();
      press("Escape");
      await practiceCloses();
      Places.back();
    }
  },

  // Someone who controls the computer by voice says the words they see on a button,
  // so its spoken name must have them too, in the same order (WCAG 2.5.3)
  async buttons_are_named_by_their_words() {
    const flat = (text) => ` ${text.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, " ").trim()} `;
    const isShown = (button) => button.checkVisibility({ visibilityProperty: true });
    const checkNames = (screen) => {
      for (const button of [...document.querySelectorAll("button[aria-label]")].filter(isShown)) {
        const name = button.getAttribute("aria-label");
        const words = flat(button.innerText);        // blank when it only has a sign, like + or ★
        if (words.trim() && !flat(name).includes(words)) throw new Error(`${screen}: "${button.innerText}" is named "${name}"`);
      }
    };
    checkNames("home");
    await openSong();
    checkNames("song");
    for (const [name, open] of [["plan", PlanScreen.open], ["settings", SettingsScreen.open], ["appearance", Appearance.open]]) {
      open();
      await wait(300);
      checkNames(name);
    }
    await click(`#panel ${key("songs middle")}`);
    await until("the menu changes", () => !find("#home").classList.contains("side"));
    press("Escape");
    checkNames("home with the songs in the middle");
  },

  async first_steps_without_songs() {
    await appears("#firstTime .add-first");
    same(find("#home").classList.contains("first-time"), true, "it is the first time");
  },

  // Everything a new player goes through, from the first press on Play
  async first_practice() {
    await playSong();
    await click("#panel .setup-buttons .main");              // the input that was picked for them
    await appears(`#panel ${key("start")}`);
    same((await python("get_settings")).guitar_input, "Microphone Array (Realtek)", "the saved input");
    await click(`#panel ${key("start")}`);                   // the clicks
    const leave = await appears(`#panel .main${key("leave")}`);
    const { latency_ms: ms } = await python("get_settings");
    if (Math.abs(ms - 90) > 15) throw new Error(`the delay is 90 ms, but it measured ${ms}`);
    leave.click();
    await click("#wait button.main");                        // yes, record
    await until("practice is open", () => python("practice_status"));
    same((await python("get_settings")).record_practice, true, "recording");
    press("Escape");
    await practiceCloses();
  },

  async picking_the_guitar_with_a_double_click() {
    Setup.open();
    const use = await appears("#panel .setup-buttons .main");
    use.click();
    use.click();
    await appears(`#panel ${key("start")}`);
    await wait(200);
    same(find("#toast").classList.contains("error"), false, "an error is showing");
  },

  async looking_for_inputs_again_asks_no_more_often() {
    // Slow answers, so there is always one on its way when the button is pressed
    const call = Bridge.call;
    Bridge.call = async (name, ...args) => {
      if (name === "inputs_levels") await wait(100);
      return call(name, ...args);
    };
    Setup.open();
    for (let i = 0; i < 5; i++) {
      await click(`#panel ${key("look again")}`);
      await appears("#panel .input-row");
      await wait(120);
    }
    window.asked.inputs_levels = 0;
    await wait(1000);
    // Each one takes 100 ms, and then it waits for 50 ms
    if (window.asked.inputs_levels > 8) throw new Error(`asked ${window.asked.inputs_levels} times in a second`);
  },

  async leaving_the_clicks_stops_them() {
    Setup.open({ step: "timing" });
    await click(`#panel ${key("start")}`);
    press("Escape");
    await until("the clicks stop", async () => (await python("timing_status")) === null);
  },

  async a_guitar_that_is_not_plugged_in() {
    await playSong();
    await until("the problem shows", () => find("#wait").textContent.includes("Gone Interface"));
    press("Escape");
    await practiceCloses();
  },

  // The interface is pulled out during practice. Nothing but Close can do anything then
  async losing_the_sound_during_practice() {
    await playSong();
    await practiceOpens();
    await python("unplug");
    await until("the problem shows", () => find("#wait").textContent.includes("still plugged in"));
    for (const id of ["pauseBtn", "restartBtn", "backBtn", "hearBtn", "loopBtn", "slowerBtn"]) same(find(`#${id}`).disabled, true, id);
    same(find("#recordingSign").hidden, true, "the recording sign is gone");
    press("Escape");
    await practiceCloses();
  },

  async a_tuner_without_a_mic() {
    await click("#tunerBtn");
    await until("the problem shows", () => find(".tuner").classList.contains("problem"));
    const body = find("#panel .panel-body");
    if (body.scrollHeight > body.clientHeight + 1) throw new Error("the message doesn't fit");
  },

  async practice_and_results() {
    await openSong();
    await click(`#panel ${key("play 1")}`);
    await until("a score", async () => (await python("practice_status"))?.runs.length);
    press("Escape");
    await practiceCloses();
    same((await appears("#panel .result-score")).textContent, "100%", "the score");
    same(find(`${key("song riff")} b`).textContent, "100", "the score in the song list");
    same((await python("practice_status")).state, "finished", "practice");
    await click("#panel .result-actions .last");             // done, so back to the parts
    await appears(`#panel ${key("play 1")}`);
    same(Boolean(find("#panel .result-score")), false, "the results are still open");
  },

  async pausing_with_the_keyboard() {
    await playSong();
    await practiceOpens();
    press(" ");
    // Until the page itself knows, Space would only pause it again
    await until("it pauses", () => find("#pauseBtn").textContent.startsWith("Resume"));
    press(" ");
    await practiceOpens();
    press("Escape");
    await practiceCloses();
  },

  // Practice must never go on with nobody there
  async leaving_right_as_practice_opens() {
    for (const ms of [0, 10, 40]) {
      await playSong();
      await until("the stage opens", () => find("#practice").classList.contains("show"));
      await wait(ms);
      press("Escape");
      await practiceCloses();
      await wait(100);
      same((await python("practice_status"))?.state ?? "finished", "finished", `practice after ${ms} ms`);
    }
  },

  async leaving_a_loop_keeps_the_results() {
    await openSong();
    await click(`#panel ${key("play 1")}`);
    await until("a score", async () => (await python("practice_status"))?.runs.length);
    const piece = await appears("#pieces button");
    piece.click();
    press("Escape");
    await practiceCloses();
    same((await appears("#panel .result-score")).textContent, "100%", "the score");
  },

  // Drag to the edge, so the loop is longer than what fits, then go back to the part
  async dragging_a_loop_and_going_back() {
    await openSong();
    await click(`#panel ${key("play 1")}`);
    await practiceOpens();
    const whole = await python("practice_status");
    const box = find("#tab").getBoundingClientRect();
    const point = (type, share) => find("#tab").dispatchEvent(new PointerEvent(type, {
      pointerId: 1, button: 0, bubbles: true, clientX: box.left + box.width * share, clientY: box.top + box.height / 2,
    }));
    find("#tab").setPointerCapture = () => {};              // only a real pointer can be captured
    point("pointerdown", 0.3);
    point("pointermove", 0.5);
    await until("the song stops", async () => (await python("practice_status")).state === "paused");
    point("pointermove", 0.6);
    point("pointerup", 0.6);
    const looped = await until("it loops", async () => {
      const status = await python("practice_status");
      return status.came_from && status;
    });
    if (looped.end_s - looped.start_s >= whole.end_s - whole.start_s) throw new Error("the loop is as long as the part");
    await until("the button goes back", () => find("#loopBtn").textContent.startsWith("Whole part"));
    press("l");
    await until("the whole part is back", async () => (await python("practice_status")).came_from === null);
    await until("the page knows", () => !find("#practiceTitle").textContent.includes("loop"));
    press("Escape");
    await practiceCloses();
  },

  async hearing_it_first() {
    await playSong();
    await practiceOpens();
    press("h");
    await until("the guitar plays", () => find("#hearBtn").textContent.startsWith("Stop"));
    press("h");
    await until("it is their turn", () => find("#hearBtn").textContent.startsWith("Hear it"));
    await until("it goes on by itself", isPlaying);
    press("Escape");
    await practiceCloses();
  },

  // It comes once, turns into the button, and pressing that button takes the offer
  async the_offer_to_slow_down() {
    await playSong();
    await until("the offer", () => !find("#slowAsk").hidden);
    const { slower_speed_pct: offered } = await python("practice_status");
    find("#slowAsk").click();
    await until("the speed changes", async () => (await python("practice_status")).speed_pct === offered);
    await until("only the button is left", () => find("#slowAsk").hidden && !find("#slowOffer").hidden);
    press("Escape");
    await practiceCloses();
  },

  async looping_the_hardest_section_from_the_results() {
    await openSong();
    await click(`#panel ${key("play 1")}`);
    await until("a hard section", async () => (await python("practice_status"))?.trouble_spot);
    press("Escape");
    await practiceCloses();
    await appears("#panel .run-notes .hardest");
    await click(`#panel ${key("loop hardest")}`);
    await until("it loops", async () => (await python("practice_status"))?.came_from);
    await until("the button goes back", () => find("#loopBtn").textContent.startsWith("Whole part"));
    press("Escape");
    await practiceCloses();
  },

  async renaming_a_part() {
    await openSong();
    await click(`#panel ${key("name 1")}`);
    const box = await appears(`#panel input${key("name 1")}`);
    box.value = "Solo";
    // If the browser got it too, it would press the name button and open the box again
    same(press("Enter"), true, "the page used Enter");
    await until("it is saved", async () => (await python("song", "riff")).parts[0].name === "Solo");
    await until("it shows", () => find(`#panel ${key("name 1")}`).textContent === "Solo");
  },

  async changing_the_lesson_plan() {
    const planned = async () => (await python("home")).tonight.parts.length;
    await openSong();
    const wasPlanned = await planned();
    await click(`#panel ${key("plan 1")}`);
    await until("the plan changes", async () => (await planned()) !== wasPlanned);
    await until("the button shows it", () => find(`#panel ${key("plan 1")}`).getAttribute("aria-pressed") === String(!wasPlanned));
    await click(`#panel ${key("plan 1")}`);
    await until("it changes back", async () => (await planned()) === wasPlanned);
  },

  // A double click on something that can't be undone must only ask
  async removing_a_song_takes_two_presses() {
    await openSong();
    const remove = find("#panel .panel-buttons button");
    remove.focus();
    remove.click();
    remove.click();
    await wait(300);
    same(Boolean(await python("song", "riff").then((song) => song.id)), true, "the song is still there");
    await wait(600);
    remove.click();
    await until("it is removed", () => !find(key("song riff")));
    same(Places.isOpen(), false, "the song is open");
  },

  async listening_and_then_the_tuner() {
    await openSong();
    Listen.open(await python("song", "riff"));
    await click(`#panel ${key("play")}`);
    await until("it plays", async () => (await python("listen_status"))?.state === "playing");
    press("t");
    await until("the tuner opens", () => Places.isOpen("tuner"));
    await until("the recording stops", async () => (await python("listen_status")) === null);
  },

  async starring_a_recording() {
    Listen.open(await python("song", "riff"));
    await click(`#panel ${key("star 1")}`);
    await until("it is kept", async () => (await python("song", "riff")).takes[0].starred);
    await until("the star shows it", () => find(`#panel ${key("star 1")}`).getAttribute("aria-pressed") === "true");
  },

  // ---- The first hour: test_window.py has the same heading ----

  // Two files, of which one is broken, from choosing them to a song that is ready
  async adding_songs_and_waiting() {
    await click("#firstTime .add-first");
    await until("it says which file is broken", () => find("#toast").textContent.includes("broken.wav"));
    await until("the time left shows", () => find("#songBar").textContent.includes("About 2 min left"));
    await appears(`#songBar ${key("guitar")}`);               // the guitar can be set up in the meantime
    await click(`#home ${key("open")}`);
    await until("the step fills up", () => find("#panel .step.running")?.style.getPropertyValue("--p") === "44");
    await until("the song says that it is ready", () => find("#toast").textContent.includes("sample"));
    await appears(`#panel ${key("play 1")}`);
  },

  async the_sample_song() {
    await click(key("sample"));
    await appears(`#songBar ${key("play")}`);
    same(find("#songBar").querySelectorAll(".part").length, 4, "its parts");
  },

  // No guitar and no mic: the first practice still plays the song
  async playing_without_any_input() {
    await playSong();
    await click(`#panel ${key("leave")}`);
    await click("#wait button.main");                         // yes, record
    await until("practice plays", isPlaying);
    await until("it says that nothing is scored", () => find("#hearing").textContent.includes("nothing is scored"));
    same(Object.keys((await python("practice_status")).grades).length, 0, "notes that were graded");
    same(find("#recordingSign").hidden, true, "no Recording sign");
    press("Escape");
    await practiceCloses();
  },
};

// Runs the one that is named in the page's address, and tells test_window.py how it went
(async () => {
  let problem = null;
  try {
    await until("the home menu is drawn", () => find("#home").dataset.drawn === "yes");
    await until("the start cover goes away", () => !find("#startCover"));
    await checks[location.hash.slice(1)]();
    if (window.pageErrors.length) problem = window.pageErrors.join("\n");
  } catch (error) {
    problem = [error.message, ...window.pageErrors].join("\n");
  }
  await fetch("/done", { method: "POST", body: JSON.stringify([problem]) });
})();
