// The resident's side: pairing a phone at the door, then alerts, answers and approvals.
const $ = (id) => document.getElementById(id);
const VIEWS = ["pair-form", "pair-kiosk", "pair-phone", "live"];
let words = (key) => key;
let visit = 0; // goes up whenever this screen is opened or left, so that old waits stop
let view = "";
let step = ""; // text key of the current pairing step
let problem = "";
let secret = null; // of this side of a pairing
let socket = null;
let retry = 1000;
let clock = 0; // server time minus this phone's time, in seconds
let items = new Map();

const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const fill = (key, values) => words(key).replace(/\{(\w+)\}/g, (_, name) => values[name]);

function show(next, title) {
  view = next;
  for (const id of VIEWS) $(id).hidden = id !== next;
  $("resident-title").dataset.key = title;
  $("resident-title").textContent = words(title);
}

function complain(code) {
  problem = code;
  $("resident-problem").hidden = !code;
  $("resident-problem").textContent = code ? words(code) : "";
}

function say(key) {
  step = key;
  $("pair-step").textContent = words(key);
}

// Throws the server's reason as an Error with a code the page can explain
async function post(path, body) {
  let response;
  try {
    response = await fetch(path, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body ?? {}),
    });
  } catch {
    throw new Error("failed");
  }
  const data = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(data.code ?? "failed");
  return data;
}

// ---------- opening the screen ----------

export async function showResident(token) {
  const mine = ++visit;
  complain("");
  if (token) {
    await claim(token, mine);
    return;
  }
  show("", "residentTitle");
  try {
    const { paired } = await (await fetch("/resident/me")).json();
    if (mine !== visit) return;
    if (paired) goLive();
    else askPassword();
  } catch {
    if (mine === visit) complain("failed");
  }
}

export function hideResident() {
  visit++;
  secret = null;
  $("password").value = "";
  $("link").hidden = true;
  const old = socket;
  socket = null;
  old?.close();
}

function askPassword() {
  $("pair-local").hidden = !["localhost", "127.0.0.1", "[::1]"].includes(location.hostname);
  show("pair-form", "pairTitle");
}

// ---------- pairing, on the screen at the door ----------

$("pair-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  const mine = ++visit;
  complain("");
  try {
    const started = await post("/pair/start", { password: $("password").value });
    $("password").value = "";
    if (mine !== visit) return;
    secret = started.secret;
    drawCode(started.qr);
    $("kiosk-code").textContent = "";
    $("same").hidden = true;
    say("scanCode");
    show("pair-kiosk", "pairTitle");
    while (mine === visit) {
      const { code } = await post("/pair/look", { secret });
      if (mine !== visit) return;
      if (code) {
        $("qr").toggleAttribute("hidden", true);
        $("kiosk-code").textContent = code;
        $("same").hidden = false;
        say("compareKiosk");
        $("same").focus();
        return;
      }
      await pause(1000);
    }
  } catch (error) {
    if (mine !== visit) return;
    askPassword();
    complain(error.message);
  }
});

$("same").addEventListener("click", async () => {
  try {
    await post("/pair/confirm", { secret, code: $("kiosk-code").textContent });
    $("kiosk-code").textContent = "";
    $("same").hidden = true;
    say("pairDone");
  } catch (error) {
    askPassword();
    complain(error.message);
  }
});

$("pair-cancel").addEventListener("click", () => {
  visit++;
  askPassword();
});

function drawCode(rows) {
  const svg = $("qr");
  const quiet = 4; // the empty border that scanners need
  const size = rows.length + quiet * 2;
  svg.toggleAttribute("hidden", false);
  svg.setAttribute("viewBox", `0 0 ${size} ${size}`);
  const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
  path.setAttribute("d", rows.flatMap((row, y) =>
    [...row].map((cell, x) => (cell === "1" ? `M${x + quiet} ${y + quiet}h1v1h-1z` : ""))).join(""));
  path.setAttribute("fill", "#000");
  svg.replaceChildren(path);
}

// ---------- pairing, on the phone ----------

async function claim(token, mine) {
  show("pair-phone", "pairTitle");
  $("phone-code").textContent = "";
  try {
    const claimed = await post("/pair/claim", { secret: token });
    $("phone-code").textContent = claimed.code;
    while (mine === visit) {
      await pause(1000);
      if (mine === visit && (await post("/pair/finish", { secret: claimed.secret })).ok) {
        goLive();
        return;
      }
    }
  } catch (error) {
    if (mine !== visit) return;
    show("", "pairTitle");
    complain(error.message);
  }
}

// ---------- alerts ----------

function goLive() {
  show("live", "alertsTitle");
  retry = 1000;
  connect(visit);
}

function setConnected(connected) {
  $("live-state").dataset.key = connected ? "live" : "offline";
  $("live-state").textContent = words($("live-state").dataset.key);
  for (const button of $("live").querySelectorAll("button")) button.disabled = !connected;
}

function connect(mine) {
  if (mine !== visit) return;
  setConnected(false);
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/resident`);
  socket = ws;
  ws.onmessage = (event) => {
    if (ws === socket) receive(JSON.parse(event.data));
  };
  ws.onclose = async () => {
    if (ws !== socket) return;
    setConnected(false);
    await pause(retry);
    retry = Math.min(retry * 2, 15000);
    if (mine !== visit) return;
    // The server closes the door on a phone that is no longer paired
    const me = await fetch("/resident/me").then((r) => r.json()).catch(() => null);
    if (mine !== visit) return;
    if (me && !me.paired) askPassword();
    else connect(mine);
  };
}

function send(message) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
}

function receive(message) {
  if (message.now) clock = message.now - Date.now() / 1000;
  if (message.type === "items") {
    retry = 1000;
    items = new Map(message.items.map((item) => [item.id, item]));
    renderAll();
    setConnected(true);
  } else if (message.type === "item") {
    const { item } = message;
    const fresh = !items.has(item.id);
    items.set(item.id, item);
    render(item);
    // Only say that it arrived if somebody can see it
    if (item.waiting && document.visibilityState === "visible") send({ type: "got", id: item.id });
    if (fresh || (item.waiting && !item.answer)) {
      $("announce").textContent = titleOf(item);
      navigator.vibrate?.(200);
    }
  } else if (message.type === "link") {
    $("link-url").textContent = message.url;
    $("share").textContent = words("shareLink");
    $("link").hidden = false;
    $("share").focus();
  } else if (message.type === "error") {
    complain(message.code);
  }
}

function titleOf(item) {
  if (item.fraud) return words("item_fraud");
  return words(item.wants_human ? "item_human" : `item_${item.gate}`);
}

const FIELDS = ["name", "purpose", "company", "vendor", "resident", "country", "owners", "reason", "amount", "urgent", "callback", "message", "answer"];

function valueOf(field, value) {
  if (field === "purpose") return words(`p_${value}`);
  if (field === "answer") return words(`ans_${value}`);
  if (field === "owners") return value.join(", ");
  if (field === "amount") return `₹${value.toLocaleString("en-IN")}`;
  if (field === "urgent") return words(value ? "yes" : "no");
  return value;
}

// Everything a visitor said goes in as plain text, never as HTML
function make(tag, text, name) {
  const el = document.createElement(tag);
  if (text) el.textContent = text;
  if (name) el.className = name;
  return el;
}

const same = (a, b) => ["type", "id", "answer", "accept", "approve"].every((key) => a[key] === b[key]);

// One alert. `act` receives the resident's tap; `allowed`, if given, lists the only taps to offer.
export function alertCard(item, act, allowed) {

  const { id } = item;
  const card = make("li");
  card.dataset.id = id;
  card.classList.toggle("urgent", Boolean(item.urgent || item.fraud));
  const when = make("time", new Date(item.created * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }));
  const facts = make("dl");
  for (const field of FIELDS) {
    if (item[field] === undefined || item[field] === null) continue;
    facts.append(make("dt", words(`f_${field}`)), make("dd", valueOf(field, item[field])));
  }
  card.append(make("h2", titleOf(item)), when, facts);
  const choices = make("div", "", "choices");
  const offer = (label, message, name) => {
    if (allowed && !allowed.some((tap) => same(tap, message))) return;
    const button = make("button", words(label), name);
    button.type = "button";
    button.addEventListener("click", () => act(message));
    choices.append(button);
  };

  if (item.gate === "vendor" && !item.wants_human) {
    for (const match of item.matches) card.append(make("p", fill("matchLine", match)));
    if (!item.matches.length) card.append(make("p", words("noMatch")));
    else if (item.review) card.append(make("p", words(`review_${item.review}`)));
    else {
      card.append(make("p", words("needsReview")));
      offer("reviewYes", { type: "review", id, accept: true });
      offer("reviewNo", { type: "review", id, accept: false }, "danger");
    }
  }
  if (item.gate === "approve") {
    const state = make("p", "", "state");
    card.append(state);
    const left = item.expires - Date.now() / 1000 - clock;
    if (item.state === "awaiting" && left <= 0) item.state = "expired"; // the server decides the same
    state.textContent = fill(`s_${item.state}`, { time: remaining(left) });
    const decision = (approve) => ({ type: "decide", id, approve, hash: item.hash });
    if (item.state === "awaiting") offer("approve", decision(true), "dark");
    if (["awaiting", "held"].includes(item.state)) offer("deny", decision(false), "danger");
  }
  if (item.waiting && !item.answer) {
    for (const answer of item.options ?? []) {
      offer(`ans_${answer}`, { type: "answer", id, answer });
    }
  }
  if (choices.children.length) card.append(choices);
  return card;
}

function render(item) {
  const card = alertCard(item, (message) => {
    complain("");
    send(message);
  });
  const old = $("items").querySelector(`[data-id="${item.id}"]`);
  if (old) {
    const focused = old.contains(document.activeElement);
    old.replaceWith(card);
    if (focused) {
      card.tabIndex = -1;
      card.focus();
    }
  } else {
    $("items").prepend(card);
  }
  $("empty").hidden = true;
}

function renderAll() {
  $("items").replaceChildren();
  $("empty").hidden = items.size > 0;
  for (const item of items.values()) render(item);
}

export const remaining = (seconds) => {
  const s = Math.max(0, Math.ceil(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
};

setInterval(() => {
  for (const item of view === "live" ? items.values() : []) {
    if (item.gate !== "approve" || item.state !== "awaiting") continue;
    const left = item.expires - Date.now() / 1000 - clock;
    if (left <= 0) render(item);
    else $("items").querySelector(`[data-id="${item.id}"] .state`).textContent = fill("s_awaiting", { time: remaining(left) });
  }
}, 1000);

$("new-link").addEventListener("click", () => send({ type: "link" }));
$("share").addEventListener("click", async () => {
  const url = $("link-url").textContent;
  try {
    if (navigator.share) await navigator.share({ url });
    else {
      await navigator.clipboard.writeText(url);
      $("share").textContent = words("copied");
    }
  } catch {
    getSelection().selectAllChildren($("link-url")); // cancelled or not allowed: ready to copy by hand
  }
});
$("clear").addEventListener("click", () => {
  if (confirm(words("clearSure"))) send({ type: "clear" });
});
$("unpair").addEventListener("click", async () => {
  if (!confirm(words("unpairSure"))) return;
  try {
    await post("/resident/unpair");
    hideResident();
    askPassword();
  } catch (error) {
    complain(error.message);
  }
});

export function translateResident(t) {
  words = t;
  if (!view && !problem) return;
  $("resident-title").textContent = words($("resident-title").dataset.key);
  if (step) $("pair-step").textContent = words(step);
  if ($("live-state").dataset.key) $("live-state").textContent = words($("live-state").dataset.key);
  complain(problem);
  if (view === "live") renderAll();
}
