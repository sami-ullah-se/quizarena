"use strict";

const $ = (selector) => document.querySelector(selector);
const LETTERS = "ABCD";
const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
let info = { seconds_per_question: 20, public_url: "" };
let run = 0;          // changes when the view changes, so late answers of an old view are ignored
let poller, ticker, nextTimer;
let room = null;      // the room as the server last described it
let stage = "";       // lobby, count, question, message or result

/* ---------- Helpers ---------- */

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

async function api(method, path, body, headers = {}) {
  const options = { method, headers: { ...headers } };
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options).catch(() => { throw new Error("No connection to the server."); });
  const data = await response.json().catch(() => null);
  if (response.ok) return data;
  const detail = data?.detail;
  if (!Array.isArray(detail)) throw new Error(detail || "Something went wrong.");
  const field = detail[0].loc.at(-1);
  throw new Error(field === "name" ? "Names can use letters, numbers, spaces, dots and hyphens." : `${field}: ${detail[0].msg}`);
}

function notify(node, text, kind = "") {
  node.textContent = text;
  node.className = `notice ${kind}`;
  node.hidden = !text;
}

// Disable the form while it is sent, so a double click sends once.
function onSubmit(form, work) {
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const notice = form.querySelector(".notice");
    const button = form.querySelector("button[type=submit]");
    notify(notice, "");
    button.disabled = true;
    try {
      await work(new FormData(form), notice);
    } catch (error) {
      notify(notice, error.message, "bad");
    } finally {
      button.disabled = false;
    }
  });
}

const session = () => JSON.parse(sessionStorage.getItem("quizarena") || "null");
const saveSession = (value) => sessionStorage.setItem("quizarena", JSON.stringify(value));
const roomApi = (method, path, body) =>
  api(method, `/api/rooms/${session()?.code}${path}`, body, { "X-Player-Token": session()?.token || "" });

/* ---------- Sound (off until the player turns it on) ---------- */

let audio = null;
let sound = localStorage.getItem("quizarena-sound") === "on";

function beep(...notes) {
  if (!sound) return;
  audio ||= new AudioContext();
  notes.forEach((frequency, i) => {
    const at = audio.currentTime + i * 0.1;
    const wave = audio.createOscillator();
    const volume = audio.createGain();
    wave.frequency.value = frequency;
    volume.gain.setValueAtTime(0.12, at);
    volume.gain.exponentialRampToValueAtTime(0.001, at + 0.18);
    wave.connect(volume).connect(audio.destination);
    wave.start(at);
    wave.stop(at + 0.2);
  });
}

function showSound() {
  $("#sound").textContent = sound ? "Sound on" : "Sound off";
  $("#sound").setAttribute("aria-pressed", sound);
}
$("#sound").addEventListener("click", () => {
  sound = !sound;
  localStorage.setItem("quizarena-sound", sound ? "on" : "off");
  showSound();
  beep(660);
});

/* ---------- Views: #home, #join/QZ-1234, #play, #leaderboard, #questions ---------- */

function route() {
  run += 1;
  clearInterval(poller);
  clearInterval(ticker);
  clearTimeout(nextTimer);
  if (location.hash === "#main") return;
  const [name, code] = location.hash.slice(1).split("/");
  let view = ["leaderboard", "questions"].includes(name) ? name : "home";
  if (name === "play" && session()) view = "room";
  if (name === "join" && session()?.code === code) return go("#play");

  for (const other of ["home", "room", "leaderboard", "questions"]) $(`#view-${other}`).hidden = other !== view;
  document.querySelectorAll(".site-head nav a").forEach((a) => {
    a.toggleAttribute("aria-current", a.hash === `#${view === "room" ? "home" : view}`);
  });
  scrollTo({ top: 0, behavior: "instant" });
  if (view === "room") enterRoom();
  if (view === "leaderboard") loadBoards();
  if (view === "home") {
    $("#resume").hidden = !session() || session().done;
    if (name === "join" && code) {
      $("#join-form").elements.code.value = code;
      jump("join-form", "instant");
    }
  }
}
window.addEventListener("hashchange", route);

// Changing the hash already runs route(). Run it directly only when the hash stays the same.
function go(hash) {
  if (location.hash === hash) route();
  else location.hash = hash;
}

function jump(id, behavior = calm ? "instant" : "smooth") {
  const form = document.getElementById(id);
  form.scrollIntoView({ block: "center", behavior });
  (id === "join-form" && form.elements.code.value ? form.elements.name : form.querySelector("input")).focus({ preventScroll: true });
}
document.querySelectorAll("[data-jump]").forEach((b) => b.addEventListener("click", () => jump(b.dataset.jump)));

/* ---------- Home ---------- */

function optionButtons(texts, pick) {
  return texts.map((text, i) => {
    const button = el("button", { type: "button", className: "option" }, el("b", { textContent: LETTERS[i] }), text);
    button.addEventListener("click", () => pick(i));
    return button;
  });
}

function mark(buttons, right, picked) {
  buttons.forEach((b, i) => {
    b.disabled = true;
    b.classList.toggle("dim", i !== right);
    b.classList.toggle("right", i === right);
    b.classList.toggle("picked", i === picked);
  });
}

const demoButtons = optionButtons(["80", "8080", "443", "22"], (i) => {
  mark(demoButtons, 2, i);
  const feedback = $("#demo .feedback");
  feedback.textContent = i === 2 ? "Correct. That would be 10 points." : "Not quite, it is C. Port 443 carries HTTPS.";
  feedback.className = `feedback ${i === 2 ? "good" : "bad"}`;
});
$("#demo .options").append(...demoButtons);

function radio(name, value, checked, ...children) {
  return el("label", {}, el("input", { type: "radio", name, value, checked }), ...children);
}

// The slider ends at what the chosen category holds, for example 25.
let bank = {};
function showAmount() {
  const slider = $("#amount");
  const category = new FormData($("#create-form")).get("category") || "Mixed";
  const have = bank[category] ?? 100;
  slider.max = Math.min(100, Math.max(10, Math.floor(have / 5) * 5));
  $("#amount-value").textContent = slider.value;
  const minutes = Math.ceil(slider.value * info.seconds_per_question / 60);
  $("#amount-hint").textContent = `Takes up to ${minutes} minutes.${slider.max < 100 ? ` ${category} has ${have} questions, choose Mixed for a longer quiz.` : ""}`;
}
$("#amount").addEventListener("input", showAmount);

async function loadCategories() {
  const categories = await api("GET", "/api/categories");
  const total = categories.reduce((sum, c) => sum + c.count, 0);
  const chosen = new FormData($("#create-form")).get("category") || "Mixed";
  $("#cats").replaceChildren(...[{ name: "Mixed", count: total }, ...categories].map((c) => {
    const card = radio("category", c.name, c.name === chosen, el("span", { textContent: c.name }), el("small", { textContent: `${c.count} questions` }));
    card.className = "cat";
    return card;
  }));
  bank = Object.fromEntries([["Mixed", total], ...categories.map((c) => [c.name, c.count])]);
  showAmount();
  $("#question-category").replaceChildren(...categories.map((c) => new Option(c.name, c.name)));
  $("#board-filter").replaceChildren(...["All", "Mixed", ...categories.map((c) => c.name)].map((name) =>
    radio("board", name === "All" ? "" : name, name === "All", el("span", { textContent: name }))));
  $("#bank").textContent = `${total} questions in ${categories.length} categories`;
}

const nameFields = document.querySelectorAll("#create-form [name=name], #join-form [name=name]");
nameFields.forEach((field) => { field.value = localStorage.getItem("quizarena-name") || ""; });

async function joinRoom(code, name) {
  const joined = await api("POST", `/api/rooms/${code}/join`, { name });
  localStorage.setItem("quizarena-name", joined.name);
  nameFields.forEach((field) => { field.value = joined.name; });
  saveSession({ code, name: joined.name, token: joined.token });
  go("#play");
}

async function createRoom(category, name, solo, questions) {
  const created = await api("POST", "/api/rooms", { category, solo, lobby: !solo, questions });
  await joinRoom(created.code, name);
}

$("#create-form").addEventListener("change", () => {
  showAmount();
  $("#create-submit").textContent = $("#create-form").elements.mode.value === "solo" ? "Start quiz" : "Open a room";
});
onSubmit($("#create-form"), (data) => createRoom(data.get("category") || "Mixed", data.get("name"), data.get("mode") === "solo", Number(data.get("questions"))));
onSubmit($("#join-form"), (data) =>
  joinRoom(data.get("code").toUpperCase().replace(/^QZ-?/, "QZ-"), data.get("name")));

/* ---------- Room ---------- */

function setStage(name) {
  stage = name;
  $("#lobby").hidden = name !== "lobby";
  $("#count").hidden = name !== "count";
  $("#question-box").hidden = name !== "question";
  $("#result").hidden = name !== "result";
  if (name !== "message") $("#message").textContent = "";
  $("#leaderboard").classList.toggle("lobby", name === "lobby");
  $("#board-title").textContent = name === "lobby" ? "In the lobby" : "Scores";
}

function say(text) {
  setStage("message");
  $("#message").textContent = text;
}

async function enterRoom() {
  const mine = run;
  say("Loading…");
  $("#leaderboard").replaceChildren();
  $("#room-code").textContent = session().code;
  await refreshRoom();
  if (mine !== run) return;
  poller = setInterval(refreshRoom, 1500);
  nextQuestion();
}

async function refreshRoom() {
  const mine = run;
  try {
    const data = await roomApi("GET", "");
    if (mine !== run) return;
    room = data;
  } catch (error) {
    if (mine === run && /No room/.test(error.message)) leave(error.message);
    return;
  }
  const solo = room.max_players === 1;
  $("#room-category").textContent = `${room.category}, ${room.total} questions${solo ? ", solo" : ""}`;
  const alone = room.players.length < 2;
  $("#start-game").disabled = alone;
  $("#wait-hint").textContent = alone ? "Waiting for another player to join." : `${room.players.length} players are here. Anyone can start.`;
  drawBoard(room.players);
  if (stage === "lobby" && room.started) countdown();
}

// Rows slide to their new place when the order changes.
function drawBoard(rows) {
  const list = $("#leaderboard");
  const before = new Map([...list.children].map((li) => [li.dataset.player, li.getBoundingClientRect().top]));
  list.replaceChildren(...rows.map((row) => {
    const li = el("li", { className: row.player === session()?.name ? "me" : "" },
      el("span", { textContent: row.player }), el("span", { textContent: row.score }));
    li.dataset.player = row.player;
    return li;
  }));
  if (calm) return;
  for (const li of list.children) {
    const moved = before.get(li.dataset.player) - li.getBoundingClientRect().top;
    if (moved) li.animate([{ transform: `translateY(${moved}px)` }, { transform: "none" }], { duration: 280, easing: "cubic-bezier(0.77, 0, 0.175, 1)" });
  }
}

function leave(reason = "") {
  if (stage === "lobby") roomApi("POST", "/leave").catch(() => {});  // free the place for somebody else
  sessionStorage.removeItem("quizarena");
  go("#home");
  if (reason) notify($("#join-form .notice"), reason, "bad");
}
$("#leave").addEventListener("click", () => {
  if (stage === "result") leave();
  else $("#leave-dialog").showModal();
});
$("#leave-dialog").addEventListener("close", () => {
  if ($("#leave-dialog").returnValue === "leave") leave();
  $("#leave-dialog").returnValue = "";
});

/* Lobby */

function showLobby() {
  const { code } = session();
  const link = `${info.public_url || location.origin}/#join/${code}`;
  $("#qr").src = `/api/rooms/${code}/qr.svg`;
  $("#share-link").textContent = link;
  $("#local-hint").hidden = !/^https?:\/\/(localhost|127\.)/.test(link);
  $("#copy").textContent = "Copy invite link";
  setStage("lobby");
}

$("#copy").addEventListener("click", async () => {
  const text = $("#share-link").textContent;
  try {
    await navigator.clipboard.writeText(text);  // works on https and localhost only
  } catch {
    const box = el("textarea", { value: text });
    document.body.append(box);
    box.select();
    document.execCommand("copy");
    box.remove();
  }
  $("#copy").textContent = "Link copied";
});

$("#start-game").addEventListener("click", async () => {
  const notice = $("#lobby .notice");
  notify(notice, "");
  try {
    await roomApi("POST", "/start");
    if (stage === "lobby") countdown();
  } catch (error) {
    notify(notice, error.message, "bad");
  }
});

function countdown() {
  setStage("count");
  clearInterval(ticker);
  let left = 3;
  const tick = () => {
    if (left === 0) {
      clearInterval(ticker);
      return nextQuestion();
    }
    $("#count").textContent = left;
    beep(440);
    left -= 1;
  };
  tick();
  ticker = setInterval(tick, 800);
}

/* Question */

function drawSteps(list, results, total) {
  list.classList.toggle("many", total > 10);
  list.style.setProperty("--columns", Math.min(total, 25));
  list.replaceChildren(...Array.from({ length: total }, (_, i) =>
    el("li", { className: results[i] || (i === results.length ? "now" : "") })));
}

async function nextQuestion() {
  const mine = run;
  clearInterval(ticker);
  clearTimeout(nextTimer);
  let data;
  try {
    data = await roomApi("POST", "/next");
  } catch (error) {
    if (mine !== run) return;
    if (/Join the room|No room/.test(error.message)) return leave(error.message);
    say(`${error.message} Trying again…`);
    nextTimer = setTimeout(nextQuestion, 2000);
    return;
  }
  if (mine !== run) return;
  if (data.status === "lobby") return showLobby();
  if (data.status === "finished") return showResult(data);
  if (data.status === "wait") {
    say(data.message);
    nextTimer = setTimeout(nextQuestion, 1000);
    return;
  }
  showQuestion(data);
}

function showQuestion(data) {
  const q = data.question;
  setStage("question");
  drawSteps($("#steps"), data.results, data.total);
  $("#progress").textContent = `Question ${data.number} of ${data.total}`;
  $("#topic").textContent = q.category === q.topic ? q.topic : `${q.category}: ${q.topic}`;
  $("#question-text").textContent = q.question;
  $("#feedback").textContent = "";
  $("#next").hidden = true;
  $("#next").textContent = data.number === data.total ? "See your result" : "Next question";
  $("#options").replaceChildren(...optionButtons(q.options, (i) => sendAnswer(q.id, i)));
  if (!$("#leave-dialog").open) $("#question-text").focus({ preventScroll: true });
  // On a phone the player has scrolled down to the last options: bring the new question back.
  if ($("#stage").getBoundingClientRect().top < 0) $("#stage").scrollIntoView();
  startTimer(data.seconds_left);
}

function startTimer(seconds) {
  const bar = $("#timer-bar");
  const end = Date.now() + seconds * 1000;
  const box = $("#question-box");
  const tick = () => {
    const left = Math.max(0, Math.ceil((end - Date.now()) / 1000));
    if ($("#seconds").textContent !== `${left} s`) {
      $("#seconds").textContent = `${left} s`;
      box.classList.toggle("low", left <= 5);
      if (left <= 5 && left > 0) beep(330);
    }
    if (Date.now() < end) return;
    clearInterval(ticker);
    $("#options").querySelectorAll("button").forEach((b) => { b.disabled = true; });
    after("Time is up. This one counts as missed.", "bad", "missed");
  };
  box.classList.remove("low");
  bar.getAnimations().forEach((a) => a.cancel());
  bar.animate([{ transform: `scaleX(${seconds / info.seconds_per_question})` }, { transform: "scaleX(0)" }],
    { duration: seconds * 1000, fill: "forwards" });
  tick();
  ticker = setInterval(tick, 200);
}

async function sendAnswer(questionId, choice) {
  const mine = run;
  const buttons = [...$("#options").children];
  if (buttons[choice].disabled) return;
  clearInterval(ticker);
  $("#timer-bar").getAnimations().forEach((a) => a.pause());
  buttons.forEach((b) => { b.disabled = true; });
  try {
    const result = await roomApi("POST", "/answer", { question_id: questionId, choice });
    if (mine !== run) return;
    mark(buttons, result.correct_choice, choice);
    const streak = result.streak > 1 ? ` ${result.streak} in a row.` : "";
    if (result.correct) after(`Correct, 10 points.${streak}`, "good", "right");
    else after(`Not quite. The answer is ${LETTERS[result.correct_choice]}.`, "bad", "wrong");
    refreshRoom();
  } catch (error) {
    if (mine === run) after(error.message, "bad", "missed");
  }
}

// Feedback stays a moment, longer after a mistake. The button skips the wait.
function after(text, kind, step) {
  $("#feedback").textContent = text;
  $("#feedback").className = `feedback ${kind}`;
  $("#steps .now")?.setAttribute("class", step);
  $("#next").hidden = false;
  if (kind === "good") beep(660, 880);
  else beep(220);
  nextTimer = setTimeout(nextQuestion, kind === "good" ? 2000 : 4000);
}
$("#next").addEventListener("click", () => {
  $("#next").hidden = true;
  nextQuestion();
});

document.addEventListener("keydown", (event) => {
  if (stage !== "question" || $("#view-room").hidden || event.ctrlKey || event.metaKey || event.altKey || event.repeat) return;
  if (document.querySelector("dialog[open]")) return;
  const key = event.key.toUpperCase();
  const index = key.length === 1 ? Math.max(LETTERS.indexOf(key), "1234".indexOf(key)) : -1;
  if (index >= 0) $("#options").children[index]?.click();
});

/* Result */

function showResult(data) {
  const fresh = !session().done;
  saveSession({ ...session(), done: true });
  setStage("result");
  const share = data.correct / data.total;
  $("#result-title").textContent = `${data.correct} of ${data.total} correct`;
  $("#result-text").textContent = `${data.score} points. ${share === 1 ? "A perfect quiz." : share >= 0.7 ? "Strong result." : "Go through your answers below, then try again."}`
    + (room?.max_players > 1 ? " Scores keep updating while your friends finish." : "");
  drawSteps($("#result-steps"), data.review.map((row) => row.result), data.total);
  $("#only-wrong").checked = false;
  $("#review").className = "review";
  $("#review").replaceChildren(...data.review.map((row) => {
    const li = el("li", { className: row.result }, el("strong", { textContent: row.question }),
      el("span", { className: "good", textContent: `Answer: ${row.options[row.answer]}` }));
    if (row.result === "wrong") li.append(el("br"), el("span", { className: "bad", textContent: `You chose: ${row.options[row.choice]}` }));
    if (row.result === "missed") li.append(el("br"), el("span", { className: "bad", textContent: "You ran out of time." }));
    return li;
  }));
  $("#result-title").focus({ preventScroll: true });
  refreshRoom();
  if (fresh && share >= 0.8) celebrate();
}
$("#only-wrong").addEventListener("change", (event) => $("#review").classList.toggle("mistakes", event.target.checked));

$("#again").addEventListener("click", async () => {
  $("#again").disabled = true;
  try {
    await createRoom(room.category, session().name, room.max_players === 1, room.total);
  } catch (error) {
    $("#result-text").textContent = error.message;
  }
  $("#again").disabled = false;
});

function celebrate() {
  beep(523, 659, 784, 1047);
  if (calm) return;
  for (let i = 0; i < 48; i += 1) {
    const bit = el("i", { className: "bit" });
    bit.style.cssText = `left:${Math.random() * 100}vw;top:-20px;background:var(--${"abcd"[i % 4]})`;
    document.body.append(bit);
    bit.animate([{ transform: "none" }, { transform: `translate(${Math.random() * 160 - 80}px, 105vh) rotate(${Math.random() * 720}deg)` }],
      { duration: 1400 + Math.random() * 1200, delay: Math.random() * 300, easing: "cubic-bezier(0.3, 0.2, 0.7, 1)" }).onfinish = () => bit.remove();
  }
}

/* ---------- Leaderboard page ---------- */

function fill(body, rows, empty) {
  const columns = body.parentElement.tHead.rows[0].cells.length;
  body.replaceChildren(...(rows.length ? rows : [[empty]]).map((row) =>
    el("tr", {}, ...row.map((value) => el("td", { textContent: value, colSpan: rows.length ? 1 : columns, className: rows.length ? "" : "empty" })))));
}

async function loadTop() {
  const category = document.querySelector("[name=board]:checked")?.value || "";
  try {
    const rows = await api("GET", `/api/leaderboard${category ? `?category=${encodeURIComponent(category)}` : ""}`);
    if (category !== (document.querySelector("[name=board]:checked")?.value || "")) return;
    fill($("#top"), rows.map((r, i) => [i + 1, r.player, r.best, `${r.accuracy}%`, r.games]), "No finished quiz here yet. Play one to take first place.");
  } catch (error) {
    fill($("#top"), [], error.message);
  }
}
$("#board-filter").addEventListener("change", loadTop);

async function loadBoards() {
  loadTop();
  try {
    const rows = await api("GET", "/api/history");
    const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });
    fill($("#history"), rows.map((r) => [r.player, r.category, r.score, `${r.correct} of ${r.total}`, r.room_code, when.format(new Date(r.finished_at))]), "No finished quizzes yet.");
  } catch (error) {
    fill($("#history"), [], error.message);
  }
}

$("#clear-open").addEventListener("click", () => {
  $("#clear-form").reset();
  notify($("#clear-form .notice"), "");
  $("#clear-dialog").showModal();
});
$("#clear-cancel").addEventListener("click", () => $("#clear-dialog").close());
onSubmit($("#clear-form"), async (data) => {
  await api("DELETE", "/api/history", undefined, { "X-Admin-Key": data.get("key") });
  $("#clear-dialog").close();
  loadBoards();
});

/* ---------- Adding questions ---------- */

const adminHeaders = () => {
  if (!$("#admin-key").value) {
    $("#admin-key").focus();
    throw new Error("Enter the admin key first.");
  }
  return { "X-Admin-Key": $("#admin-key").value };
};

$("#option-fields").append(...[...LETTERS].map((letter, i) => {
  const correct = el("input", { type: "radio", name: "answer", value: i, required: true });
  correct.setAttribute("aria-label", `Option ${letter} is correct`);
  const text = el("input", { name: letter, maxLength: 120, required: true });
  text.setAttribute("aria-label", `Option ${letter}`);
  return el("div", { className: "option-field" }, el("label", {}, correct, letter), text);
}));

onSubmit($("#question-form"), async (data, notice) => {
  await api("POST", "/api/questions", {
    category: data.get("category"),
    topic: data.get("topic"),
    question: data.get("question"),
    options: [...LETTERS].map((letter) => data.get(letter)),
    answer: Number(data.get("answer")),
  }, adminHeaders());
  $("#question-form").reset();
  $("#question-category").value = data.get("category");
  notify(notice, "Question added.", "good");
  loadCategories();
});

$("#sample").href = `data:text/csv;charset=utf-8,${encodeURIComponent(
  "category,topic,question,option_a,option_b,option_c,option_d,answer\nDevOps,Linux,Which command shows the current folder?,pwd,cd,ls,mkdir,A\n")}`;

const fileField = $("#upload-form").elements.file;
const showFile = () => { $("#file-name").textContent = fileField.files[0]?.name || "Choose a file or drop it here"; };
fileField.addEventListener("change", showFile);
for (const type of ["dragover", "dragleave", "drop"]) {
  $("#drop").addEventListener(type, (event) => {
    event.preventDefault();
    $("#drop").classList.toggle("over", type === "dragover");
    if (type === "drop" && event.dataTransfer.files.length) {
      fileField.files = event.dataTransfer.files;
      showFile();
    }
  });
}

onSubmit($("#upload-form"), async (data, notice) => {
  const result = await api("POST", "/api/questions/upload", data, adminHeaders());
  $("#upload-form").reset();
  showFile();
  notify(notice, `Added ${result.added} questions. Skipped ${result.skipped_duplicates} that already existed.`, "good");
  loadCategories();
});

/* ---------- Start ---------- */

async function boot() {
  showSound();
  const facts = api("GET", "/api/info").then((data) => {
    info = data;
    $("#version").textContent = `Version ${info.version}, served by ${info.pod}`;
  }).catch(() => {});
  // Wait for the categories too: they push the join form down, and an invite link scrolls to it.
  const categories = loadCategories().catch((error) => notify($("#create-form .notice"), error.message, "bad"));
  await Promise.all([facts, categories]);
  route();
}
boot();
