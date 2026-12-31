"use strict";

const userInput = document.querySelector("#user");
const codeInput = document.querySelector("#code");
const form = document.querySelector("#review-form");
const submitBtn = document.querySelector("#submit");
const statusLine = document.querySelector("#status");
const formError = document.querySelector("#form-error");
const resultEmpty = document.querySelector("#result-empty");
const resultBody = document.querySelector("#result-body");
const resultMeta = document.querySelector("#result-meta");
const resultCode = document.querySelector("#result-code");
const resultReview = document.querySelector("#result-review");
const searchInput = document.querySelector("#search");
const historyList = document.querySelector("#history");
const historyEmpty = document.querySelector("#history-empty");
const historyCount = document.querySelector("#history-count");

const USER_KEY = "reviewbot.user";
let historyToken = 0;
let selectedId = null;

function setError(message) {
  formError.textContent = message || "";
}

function setBusy(busy) {
  submitBtn.disabled = busy;
  submitBtn.textContent = busy ? "Reviewing…" : "Get a review";
  statusLine.textContent = busy ? "Reviewing…" : "";
}

async function fetchJSON(url, options) {
  let response;
  try {
    response = await fetch(url, { cache: "no-store", ...options });
  } catch (_error) {
    throw new Error("Could not reach Reviewbot.");
  }
  if (!response.ok) {
    let message = `Request failed (${response.status}).`;
    try {
      const body = await response.json();
      if (body && typeof body.error === "string" && body.error) message = body.error;
    } catch (_error) {
      /* The status line is enough when the body is not JSON. */
    }
    throw new Error(message);
  }
  return response.json();
}

function formatTime(iso) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat(undefined, {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

function preview(text, limit) {
  const line = String(text).split("\n").find((part) => part.trim()) || "";
  const flat = line.replace(/\s+/g, " ").trim();
  if (flat.length <= limit) return flat;
  return `${flat.slice(0, limit - 1)}…`;
}

function rememberUser(user) {
  try {
    localStorage.setItem(USER_KEY, user);
  } catch (_error) {
    /* Private mode can block storage. The review is still saved on the server. */
  }
}

function showReview(review) {
  selectedId = review.id;
  resultEmpty.hidden = true;
  resultBody.hidden = false;
  resultMeta.textContent = `${review.user} · ${formatTime(review.created_at)} · #${review.id}`;
  resultCode.textContent = review.code;
  resultReview.textContent = review.review;
  markSelected();
}

function markSelected() {
  for (const button of historyList.querySelectorAll("button")) {
    const current = Number(button.dataset.id) === selectedId;
    if (current) button.setAttribute("aria-current", "true");
    else button.removeAttribute("aria-current");
  }
}

function renderHistory(reviews, query) {
  historyList.replaceChildren();
  const name = userInput.value.trim();
  if (!name) {
    historyEmpty.hidden = false;
    historyEmpty.textContent = "Enter a name to see saved reviews.";
    historyCount.textContent = "";
    return;
  }
  if (reviews.length === 0) {
    historyEmpty.hidden = false;
    historyEmpty.textContent = query
      ? "No reviews match that search."
      : "No reviews saved for this name yet.";
    historyCount.textContent = query ? "0 matches" : "0 saved";
    return;
  }
  historyEmpty.hidden = true;
  historyCount.textContent = query
    ? `${reviews.length} ${reviews.length === 1 ? "match" : "matches"}`
    : `${reviews.length} saved`;

  for (const review of reviews) {
    const item = document.createElement("li");
    const button = document.createElement("button");
    button.type = "button";
    button.dataset.id = String(review.id);

    const when = document.createElement("span");
    when.className = "when";
    when.textContent = formatTime(review.created_at);

    const snippet = document.createElement("span");
    snippet.className = "snippet";
    snippet.textContent = preview(review.code, 88) || "(empty line)";

    const notes = document.createElement("span");
    notes.className = "review-preview";
    notes.textContent = preview(review.review, 110);

    button.append(when, snippet, notes);
    button.addEventListener("click", () => openReview(review.id));
    item.append(button);
    historyList.append(item);
  }
  markSelected();
}

async function openReview(id) {
  try {
    const review = await fetchJSON(`/api/reviews/${id}`);
    showReview(review);
    setError("");
  } catch (error) {
    setError(error.message);
  }
}

async function loadHistory() {
  const token = ++historyToken;
  const user = userInput.value.trim();
  const query = searchInput.value.trim();
  if (!user) {
    renderHistory([], "");
    return;
  }
  const url = query
    ? `/api/search?user=${encodeURIComponent(user)}&q=${encodeURIComponent(query)}`
    : `/api/reviews?user=${encodeURIComponent(user)}`;
  try {
    const data = await fetchJSON(url);
    if (token !== historyToken) return;
    renderHistory(Array.isArray(data.reviews) ? data.reviews : [], query);
  } catch (error) {
    if (token !== historyToken) return;
    setError(error.message);
  }
}

function debounce(fn, wait) {
  let timer = 0;
  return (...args) => {
    window.clearTimeout(timer);
    timer = window.setTimeout(() => fn(...args), wait);
  };
}

const loadHistorySoon = debounce(loadHistory, 200);

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const user = userInput.value.trim();
  const code = codeInput.value;
  if (!user) {
    setError("Enter your name.");
    return;
  }
  if (!code.trim()) {
    setError("Paste some code first.");
    return;
  }
  setError("");
  setBusy(true);
  try {
    const review = await fetchJSON("/api/reviews", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user, code }),
    });
    rememberUser(user);
    showReview(review);
    await loadHistory();
  } catch (error) {
    setError(error.message);
  } finally {
    setBusy(false);
  }
});

codeInput.addEventListener("keydown", (event) => {
  if (event.key === "Tab") {
    event.preventDefault();
    const start = codeInput.selectionStart;
    const end = codeInput.selectionEnd;
    codeInput.setRangeText("\t", start, end, "end");
    return;
  }
  if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
    event.preventDefault();
    form.requestSubmit();
  }
});

userInput.addEventListener("input", () => {
  rememberUser(userInput.value.trim());
  loadHistorySoon();
});

searchInput.addEventListener("input", loadHistorySoon);

try {
  const saved = localStorage.getItem(USER_KEY);
  if (saved) userInput.value = saved;
} catch (_error) {
  /* Ignore storage failures and start blank. */
}

loadHistory();
