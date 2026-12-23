"use strict";

const $ = (selector) => document.querySelector(selector);
let timer = null;
let poller = null;
let solo = false;

async function api(method, path, body, headers = {}) {
  const options = { method, headers: { ...headers } };
  if (body instanceof FormData) options.body = body;
  else if (body !== undefined) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  let response;
  try {
    response = await fetch(path, options);
  } catch {
    throw new Error("No connection to the server.");
  }
  const data = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = data?.detail;
    // FastAPI lists validation problems; show the first one in plain words.
    throw new Error(Array.isArray(detail) ? `${detail[0].loc.at(-1)}: ${detail[0].msg}` : detail || "Something went wrong.");
  }
  return data;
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
    const buttons = form.querySelectorAll("button[type=submit]");
    notify(notice, "");
    buttons.forEach((button) => { button.disabled = true; });
    try {
      await work(new FormData(form), notice, event.submitter?.value);
    } catch (error) {
      notify(notice, error.message, "bad");
    } finally {
      buttons.forEach((button) => { button.disabled = false; });
    }
  });
}

/* ---------- Views ---------- */

const session = () => JSON.parse(sessionStorage.getItem("quizarena") || "null");

function show(view) {
  for (const name of ["home", "room", "questions"]) $(`#view-${name}`).hidden = name !== view;
}

function route() {
  clearInterval(poller);
  clearInterval(timer);
  if (location.hash === "#questions") return show("questions");
  if (session()) return enterRoom();
  show("home");
  loadHistory();
}
window.addEventListener("hashchange", route);

// Changing the hash already runs route(). Run it directly only when the hash stays the same,
// otherwise the game would start twice, with two timers.
function go(hash) {
  if (location.hash === hash) route();
  else location.hash = hash;
}

/* ---------- Home ---------- */

async function loadCategories() {
  const categories = await api("GET", "/api/categories");
  const total = categories.reduce((sum, c) => sum + c.count, 0);
  $("#category-select").replaceChildren(
    new Option(`Mixed: all categories (${total})`, "Mixed"),
    ...categories.map((c) => new Option(`${c.name} (${c.count})`, c.name)),
  );
  $("#question-category").replaceChildren(...categories.map((c) => new Option(c.name, c.name)));
}

async function loadHistory() {
  const rows = await api("GET", "/api/history").catch(() => []);
  $("#history").replaceChildren(...(rows.length ? rows.map((r) => {
    const tr = document.createElement("tr");
    for (const value of [r.player, r.room_code, r.category, r.score, `${r.correct} of ${r.total}`]) {
      const td = document.createElement("td");
      td.textContent = value;
      tr.append(td);
    }
    return tr;
  }) : [Object.assign(document.createElement("tr"), { innerHTML: "<td colspan=5>No finished games yet.</td>" })]));
}

async function joinRoom(code, name) {
  const joined = await api("POST", `/api/rooms/${code}/join`, { name });
  sessionStorage.setItem("quizarena", JSON.stringify({ code, name, token: joined.token }));
  go("#play");
}

onSubmit($("#create-form"), async (data, notice, mode) => {
  const room = await api("POST", "/api/rooms", { category: data.get("category"), solo: mode === "solo" });
  await joinRoom(room.code, data.get("name"));
});

onSubmit($("#join-form"), async (data) => {
  await joinRoom(data.get("code").trim().toUpperCase(), data.get("name"));
});

/* ---------- Playing ---------- */

async function enterRoom() {
  const { code } = session();
  show("room");
  try {
    const room = await api("GET", `/api/rooms/${code}`);
    $("#room-code").textContent = code;
    $("#share-code").textContent = code;
    $("#room-category").textContent = room.max_players === 1 ? `${room.category}, solo` : room.category;
    solo = room.max_players === 1;
    $("#share-hint").hidden = solo;
  } catch (error) {
    leave(error.message);
    return;
  }
  refreshBoard();
  poller = setInterval(refreshBoard, 2000);
  nextQuestion();
}

function leave(reason = "") {
  sessionStorage.removeItem("quizarena");
  go("#play");
  if (reason) notify($("#join-form .notice"), reason, "bad");
}
$("#leave").addEventListener("click", () => leave());

async function refreshBoard() {
  const { code, name } = session() || {};
  if (!code) return;
  const rows = await api("GET", `/api/rooms/${code}/leaderboard`).catch(() => null);
  if (!rows) return;
  $("#leaderboard").replaceChildren(...rows.map((row) => {
    const li = document.createElement("li");
    li.textContent = row.player;
    li.className = row.player === name ? "me" : "";
    const score = document.createElement("span");
    score.textContent = row.score;
    li.append(score);
    return li;
  }));
}

async function nextQuestion() {
  const { code, token } = session() || {};
  if (!code) return;
  clearInterval(timer);
  let data;
  try {
    data = await api("POST", `/api/rooms/${code}/next`, undefined, { "X-Player-Token": token });
  } catch (error) {
    if (/Join the room|No room/.test(error.message)) return leave(error.message);
    return say(`${error.message} Trying again…`, () => setTimeout(nextQuestion, 2000));
  }
  if (data.status === "wait") return say(data.message, () => setTimeout(nextQuestion, 1000));
  if (data.status === "finished") {
    refreshBoard();
    const more = solo ? "Your result is saved in the recent results." : "The leaderboard keeps updating while your friends play.";
    return say(`Finished: ${data.correct} of ${data.total} correct, ${data.score} points. ${more}`);
  }
  showQuestion(data);
}

function say(text, then) {
  $("#question-box").hidden = true;
  $("#message").textContent = text;
  if (then) then();
}

function showQuestion(data) {
  const q = data.question;
  $("#message").textContent = "";
  $("#question-box").hidden = false;
  $("#progress").textContent = `Question ${data.number} of ${data.total}`;
  $("#topic").textContent = `${q.category} · ${q.topic}`;
  $("#question-text").textContent = q.question;
  $("#feedback").hidden = true;
  $("#options").replaceChildren(...q.options.map((text, index) => {
    const button = document.createElement("button");
    button.type = "button";
    button.className = "option";
    const letter = document.createElement("b");
    letter.textContent = "ABCD"[index];
    button.append(letter, text);
    button.addEventListener("click", () => sendAnswer(q.id, index));
    return button;
  }));

  clearInterval(timer);
  const total = Number($("#footer").dataset.seconds || data.seconds_left);
  let left = data.seconds_left;
  const bar = $("#timer-bar");
  bar.style.transform = `scaleX(${left / total})`;
  timer = setInterval(() => {
    left -= 1;
    bar.style.transform = `scaleX(${Math.max(left, 0) / total})`;
    if (left <= 0) {
      clearInterval(timer);
      lock();
      feedback("Time is up.", "bad");
      setTimeout(nextQuestion, 1500);
    }
  }, 1000);
}

function lock() {
  document.querySelectorAll(".option").forEach((b) => { b.disabled = true; });
}

function feedback(text, kind) {
  const node = $("#feedback");
  node.textContent = text;
  node.className = `feedback notice ${kind}`;
  node.hidden = false;
}

async function sendAnswer(questionId, choice) {
  const { code, token } = session();
  clearInterval(timer);
  lock();
  try {
    const result = await api("POST", `/api/rooms/${code}/answer`, { question_id: questionId, choice }, { "X-Player-Token": token });
    document.querySelectorAll(".option").forEach((b, i) => {
      b.classList.toggle("dim", i !== result.correct_choice);
      b.classList.toggle("right", i === result.correct_choice);
    });
    feedback(result.correct ? `Correct! ${result.score} points.` : `Not quite. The answer was ${"ABCD"[result.correct_choice]}.`,
      result.correct ? "good" : "bad");
    refreshBoard();
  } catch (error) {
    feedback(error.message, "bad");
  }
  setTimeout(nextQuestion, 1800);
}

/* ---------- Clearing the results ---------- */

$("#clear-open").addEventListener("click", () => {
  $("#clear-form").hidden = false;
  $("#clear-form").elements.key.focus();
});

$("#clear-cancel").addEventListener("click", () => {
  $("#clear-form").reset();
  $("#clear-form").hidden = true;
});

onSubmit($("#clear-form"), async (data) => {
  await api("DELETE", "/api/history", undefined, { "X-Admin-Key": data.get("key") });
  $("#clear-form").reset();
  $("#clear-form").hidden = true;
  await loadHistory();
});

/* ---------- Adding questions ---------- */

const adminHeaders = () => ({ "X-Admin-Key": $("#admin-key").value });

onSubmit($("#question-form"), async (data, notice) => {
  await api("POST", "/api/questions", {
    category: data.get("category"),
    topic: data.get("topic"),
    question: data.get("question"),
    options: ["a", "b", "c", "d"].map((key) => data.get(key)),
    answer: Number(data.get("answer")),
  }, adminHeaders());
  $("#question-form").reset();
  notify(notice, "Question added.", "good");
  loadCategories();
});

onSubmit($("#upload-form"), async (data, notice) => {
  const result = await api("POST", "/api/questions/upload", data, adminHeaders());
  $("#upload-form").reset();
  notify(notice, `Added ${result.added} questions. Skipped ${result.skipped_duplicates} that already existed.`, "good");
  loadCategories();
});

/* ---------- Start ---------- */

api("GET", "/api/info").then((info) => {
  $("#footer").textContent = `Version ${info.version}, served by ${info.pod}`;
  $("#footer").dataset.seconds = info.seconds_per_question;
}).catch(() => {});
loadCategories().catch(() => {});
route();
