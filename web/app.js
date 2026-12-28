import { mountFace, setMood, setState, speakTimed, stopSpeaking } from "./avatar.js";
import * as audio from "./audio.js";
import { showLanding, translateLanding } from "./landing.js";
import { hideResident, showResident, translateResident } from "./resident.js";
import { STRINGS } from "./strings.js";

const GATES = ["door", "call", "vendor", "approve"];
// On GitHub Pages there is no server to talk to, so the page plays a recorded conversation
const PAGES = document.documentElement.dataset.site === "pages";
const READY = PAGES ? ["door"] : GATES;

const $ = (id) => document.getElementById(id);
const t = (key) => STRINGS[lang][key];

let lang = localStorage.getItem("lang") === "hi" ? "hi" : "en";
let gate = null;
let socket = null;
let status = "idle";
let problem = null;
let line = 0; // the line Dehleez is saying now; 0 when quiet
let attempt = 0; // goes up with every Start or hang-up
let mouthCues = []; // for the sentence about to arrive

// ---------- language ----------

function setLang(next) {
  lang = next;
  localStorage.setItem("lang", lang);
  document.documentElement.lang = lang;
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  for (const el of document.querySelectorAll("[data-i18n-label]")) el.setAttribute("aria-label", t(el.dataset.i18nLabel));
  for (const el of document.querySelectorAll(".langs")) {
    el.textContent = t("otherLanguage");
    el.lang = lang === "en" ? "hi" : "en";
  }
  $("start").textContent = t(PAGES ? "play" : "start");
  $("notice").textContent = t(PAGES ? "sampleNote" : "privacy");
  translateLanding(t);
  translateResident(t);
  if (gate) labelGate();
  setStatus(status);
  showProblem(problem);
  setTitle();
  send({ type: "lang", lang });
}

function setTitle() {
  document.title = `${t(gate ? `${gate}Title` : screen === "resident" ? "residentTitle" : "pageTitle")}${gate || screen === "resident" ? " | Dehleez" : ""}`;
}

function labelGate() {
  $("gate-title").textContent = t(`${gate}Title`);
  $("gate-intro").textContent = t(!READY.includes(gate) ? "getFirst" : canStart() ? `${gate}Intro` : "needsLink");
  $("before").hidden = !canStart() || !$("controls").hidden;
  for (const tab of document.querySelectorAll(".tabs a")) {
    tab.toggleAttribute("aria-current", tab.hash === location.hash);
  }
}

// ---------- screens ----------

// Callers come with a private link. The token leaves the address bar at once.
const callToken = () => sessionStorage.getItem("call");
const canStart = () => READY.includes(gate) && (gate !== "call" || Boolean(callToken()));

function takeToken() {
  const [name, token] = location.hash.slice(1).split("=");
  if (!token || !["call", "pair"].includes(name)) return null;
  history.replaceState(null, "", name === "call" ? "#call" : "#resident");
  if (name === "call") sessionStorage.setItem("call", token);
  return name === "pair" ? token : null;
}

let screen = "";

function route() {
  const pairing = PAGES ? null : takeToken();
  const name = location.hash.slice(1);
  const next = GATES.includes(name) ? "talk" : name === "resident" && !PAGES ? "resident" : "home";
  if (next === "home" && screen === "home") return; // a link within the page
  screen = next;
  hangUp();
  gate = screen === "talk" ? name : null;
  for (const id of ["home", "talk", "resident"]) $(`screen-${id}`).hidden = id !== screen;
  $("captions").replaceChildren();
  showProblem(null);
  setTitle();
  if (gate) labelGate();
  if (screen === "resident") showResident(pairing);
  else hideResident();
  if (screen === "home") showLanding(name);
  else scrollTo({ top: 0, behavior: "instant" });
}

function setStatus(next) {
  status = next;
  $("status").dataset.state = next;
  $("status").textContent = t(next);
  setState(next);
}

function showProblem(code) {
  problem = code;
  $("problem").hidden = !code;
  $("problem").textContent = code ? t(code) : "";
}

function setActive(active) {
  $("screen-talk").classList.toggle("active", active);
  $("before").hidden = active || !canStart();
  $("controls").hidden = !active;
}

// Subtitles: only the latest line from each side
function caption(who, text) {
  const words = document.createElement("p");
  words.className = who;
  words.textContent = text;
  const speaker = document.createElement("span");
  speaker.className = "visually-hidden";
  speaker.textContent = `${t(who)}: `;
  words.prepend(speaker);
  if (who === "you") $("captions").replaceChildren(words);
  else {
    $("captions").querySelector(".dehleez")?.remove();
    $("captions").append(words);
  }
}

// ---------- conversation ----------

function send(message) {
  if (socket?.readyState === WebSocket.OPEN) socket.send(JSON.stringify(message));
}

// What to show when nobody is talking
const resting = () => (audio.micOn() ? "listening" : "idle");

function quiet() {
  line = 0;
  audio.stopPlayback();
  stopSpeaking();
  setStatus(resting());
}

function interrupt() {
  if (status === "speaking" || status === "thinking") send({ type: "stop" });
  quiet();
}

function hangUp() {
  const old = socket;
  socket = null; // its late events are now ignored
  attempt++;
  old?.close();
  audio.closeMic();
  quiet();
  setMood("neutral");
  setActive(false);
}

// End the conversation and say why
function giveUp(code) {
  hangUp();
  showPartial("");
  showProblem(code);
  $("start").focus();
}

async function start() {
  hangUp();
  audio.unlock(); // must happen inside the tap
  if (PAGES) {
    playSample();
    return;
  }
  $("captions").replaceChildren();
  showProblem("connecting");
  const mine = ++attempt;
  try {
    const opened = await audio.openMic({
      onFrame: (frame) => {
        // If the network cannot keep up, drop audio rather than fall behind.
        if (socket?.readyState === WebSocket.OPEN && socket.bufferedAmount < 64000) socket.send(frame);
      },
      onLost: () => giveUp("mic_lost"),
      wanted: () => mine === attempt,
    });
    if (opened) connect();
  } catch (error) {
    if (mine === attempt) giveUp(error.name === "NotAllowedError" ? "mic_denied" : "mic_missing");
  }
}

function connect() {
  const ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws`);
  ws.binaryType = "arraybuffer";
  socket = ws;
  ws.onopen = () => {
    if (ws !== socket) return;
    showProblem(null);
    setActive(true);
    send({ type: "start", gate, lang, token: gate === "call" ? callToken() : null });
    $("stop").focus();
  };
  ws.onmessage = (event) => {
    if (ws !== socket) return;
    if (event.data instanceof ArrayBuffer) {
      playSentence(event.data);
      return;
    }
    const message = JSON.parse(event.data);
    receive[message.type]?.(message);
  };
  ws.onclose = (event) => {
    if (ws !== socket) return;
    if (event.code !== 1000) {
      giveUp("lost");
      return;
    }
    socket = null; // a proper goodbye: let him finish speaking
    audio.closeMic();
    setActive(false);
    $("start").focus();
  };
}

const receive = {
  voice({ stt }) {
    if (!stt) giveUp("no_stt");
  },
  status({ value }) {
    if (value === "listening") showProblem(null);
    setStatus(value);
  },
  partial({ text }) {
    showPartial(text);
  },
  heard({ text }) {
    showPartial("");
    caption("you", text);
    setStatus("thinking");
  },
  cancel({ id }) {
    if (id >= line) quiet();
  },
  async say({ id, text, mood, voice }) {
    line = id;
    showPartial("");
    caption("dehleez", text);
    setMood(mood);
    if (voice && audio.canPlay()) {
      setStatus("thinking"); // until the first sound arrives
      return;
    }
    setStatus("speaking");
    if (await speakTimed(text)) finished(id);
  },
  async said({ id }) {
    if (id === line && audio.canPlay() && (await audio.playedOut())) finished(id);
  },
  mouth({ cues }) {
    mouthCues = cues;
  },
  error({ code }) {
    if (code === "link_expired") {
      sessionStorage.removeItem("call");
      giveUp(code);
      labelGate();
      return;
    }
    if (["busy", "expired", "too_fast"].includes(code)) {
      giveUp(code);
      return;
    }
    showPartial("");
    showProblem(code);
    setStatus(resting());
  },
};

// Binary message: line id, sample rate, then 16-bit samples
function playSentence(buffer) {
  const [id, rate] = new Uint32Array(buffer, 0, 2);
  if (id !== line || !audio.canPlay()) return;
  setStatus("speaking");
  audio.play(new Int16Array(buffer, 8), rate, mouthCues);
}

function finished(id) {
  if (id !== line) return;
  line = 0;
  stopSpeaking();
  setStatus(resting());
  setMood("neutral");
}

function showPartial(text) {
  $("partial").textContent = text;
  $("partial").hidden = !text;
}

$("start").addEventListener("click", start);
$("stop").addEventListener("click", interrupt);
$("human").addEventListener("click", () => send({ type: "human" }));
$("end").addEventListener("click", () => (PAGES ? hangUp() : send({ type: "end" })));

// ---------- the recorded conversation on GitHub Pages ----------

const pause = (ms) => new Promise((done) => setTimeout(done, ms));

async function playSample() {
  const mine = attempt;
  const stopped = () => mine !== attempt;
  $("captions").replaceChildren();
  let lines;
  try {
    const response = await fetch(`sample-${lang}.json`);
    if (!response.ok) throw new Error(response.status);
    lines = await response.json();
  } catch {
    if (!stopped()) giveUp("noSample");
    return;
  }
  if (stopped()) return;
  setActive(true);
  for (const { who, text, mood, rate, sentences } of lines) {
    if (who === "you") {
      setStatus("listening");
      const words = text.split(" ");
      for (let i = 1; i <= words.length; i++) {
        await pause(260);
        if (stopped()) return;
        showPartial(words.slice(0, i).join(" "));
      }
      showPartial("");
      caption("you", text);
      setStatus("thinking");
      await pause(700);
      if (stopped()) return;
      continue;
    }
    caption("dehleez", text);
    setMood(mood);
    setStatus("speaking");
    if (audio.canPlay()) {
      for (const { pcm, cues } of sentences) {
        const bytes = Uint8Array.from(atob(pcm), (c) => c.charCodeAt(0));
        audio.play(new Int16Array(bytes.buffer), rate, cues);
      }
      await audio.playedOut();
    } else {
      await speakTimed(text);
    }
    if (stopped()) return;
    stopSpeaking();
  }
  hangUp();
}


for (const button of document.querySelectorAll(".langs")) {
  button.addEventListener("click", () => {
    if (PAGES) hangUp(); // the recording is in one language
    setLang(lang === "en" ? "hi" : "en");
  });
}
mountFace(document.querySelector(".portrait"));
addEventListener("hashchange", () => {
  route();
  if (screen !== "home") document.querySelector(`#screen-${screen} h1`).focus();
});

setLang(lang);
route();
