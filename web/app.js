import { mountFace, setMood, setMouth, setState, speakTimed, stopSpeaking } from "./avatar.js";
import * as audio from "./audio.js";

const STRINGS = {
  en: {
    language: "Language", gates: "Gates", states: "States", expressions: "Expressions",
    mouths: "Mouth shapes", captions: "Captions",
    homeTitle: "Which gate do you need?",
    homeIntro: "Dwarpal is an AI doorkeeper. It checks and explains; a person decides.",
    doorTitle: "Door", doorNote: "For someone standing outside",
    doorIntro: "Tell Dwarpal who you are and why you have come.",
    callTitle: "Caller", callNote: "For someone opening a shared link",
    callIntro: "Tell Dwarpal who is calling and why. This is a web page, not a phone line.",
    vendorTitle: "Vendor screening", vendorNote: "Check a company against a test list",
    vendorIntro: "Demo only. Companies are compared with an invented list, not a real sanctions list.",
    approveTitle: "Action approval", approveNote: "Hold a mock payment for a person",
    approveIntro: "Demo only. No real payment exists.",
    residentTitle: "Resident phone", residentNote: "Pair a phone to get alerts",
    residentSoon: "Phone pairing is not in this version yet.",
    back: "Back to the gates",
    supportTitle: "This browser",
    secure: "Secure page (HTTPS or localhost)", mic: "Microphone", audio: "Audio playback and capture",
    socket: "Live connection", yes: "Ready", no: "Not available. Dwarpal needs this to talk.",
    noSocket: "Not available. Dwarpal cannot run here.",
    faceCheck: "Check the face", neutral: "Neutral", concerned: "Concerned", refusing: "Refusing",
    faceSample: "Good evening. Please tell me who you are here to meet.",
    privacy: "When you speak, your audio is processed on our server and is not stored.",
    start: "Start",
    stop: "Stop talking", human: "Call a human", end: "End",
    idle: "Idle", listening: "Listening", thinking: "Thinking", speaking: "Speaking",
    you: "You", dwarpal: "Dwarpal",
    connecting: "Connecting.",
    lost: "The connection dropped. Press Start to begin again.",
    busy: "Dwarpal is busy with other visitors. Please try again in a minute.",
    expired: "This conversation reached its time limit. Press Start to begin again.",
    too_fast: "Too many messages at once. Press Start to begin again.",
    bad_message: "That message could not be read. Please try again.",
    mic_denied: "Dwarpal needs your microphone to talk with you. Allow it in your browser settings, then press Start.",
    mic_missing: "No microphone was found. Connect one, then press Start.",
    mic_lost: "The microphone stopped working. Press Start to begin again.",
    no_stt: "Dwarpal is not ready to listen yet. Please try again in a minute.",
    overloaded: "Dwarpal could not keep up just now. Please say it again.",
    internal: "Something went wrong on our side. Please say it again.",
  },
  hi: {
    language: "भाषा", gates: "द्वार", states: "स्थिति", expressions: "भाव",
    mouths: "मुँह के आकार", captions: "बातचीत",
    homeTitle: "आपको कौन सा द्वार चाहिए?",
    homeIntro: "द्वारपाल एक एआई दरबान है। यह जाँचता और समझाता है; फ़ैसला इंसान करता है।",
    doorTitle: "दरवाज़ा", doorNote: "बाहर खड़े व्यक्ति के लिए",
    doorIntro: "द्वारपाल को बताइए कि आप कौन हैं और क्यों आए हैं।",
    callTitle: "कॉलर", callNote: "भेजा गया लिंक खोलने वाले के लिए",
    callIntro: "बताइए कि कौन बोल रहे हैं और क्यों। यह वेब पेज है, फ़ोन लाइन नहीं।",
    vendorTitle: "विक्रेता जाँच", vendorNote: "कंपनी को परीक्षण सूची से मिलाइए",
    vendorIntro: "केवल डेमो। कंपनियाँ एक काल्पनिक सूची से मिलाई जाती हैं, असली प्रतिबंध सूची से नहीं।",
    approveTitle: "काम की मंज़ूरी", approveNote: "नकली भुगतान को इंसान के लिए रोकिए",
    approveIntro: "केवल डेमो। कोई असली भुगतान नहीं होता।",
    residentTitle: "निवासी का फ़ोन", residentNote: "सूचनाओं के लिए फ़ोन जोड़िए",
    residentSoon: "फ़ोन जोड़ने की सुविधा अभी इस संस्करण में नहीं है।",
    back: "द्वारों पर वापस",
    supportTitle: "यह ब्राउज़र",
    secure: "सुरक्षित पेज (HTTPS या localhost)", mic: "माइक्रोफ़ोन", audio: "आवाज़ सुनना और भेजना",
    socket: "लाइव कनेक्शन", yes: "तैयार", no: "उपलब्ध नहीं। बात करने के लिए यह ज़रूरी है।",
    noSocket: "उपलब्ध नहीं। द्वारपाल यहाँ नहीं चल सकता।",
    faceCheck: "चेहरा जाँचिए", neutral: "सामान्य", concerned: "चिंतित", refusing: "मना करते हुए",
    faceSample: "नमस्ते। कृपया बताइए, आप किससे मिलने आए हैं?",
    privacy: "जब आप बोलते हैं, आपकी आवाज़ हमारे सर्वर पर समझी जाती है और सहेजी नहीं जाती।",
    start: "शुरू कीजिए",
    stop: "बोलना रोकिए", human: "इंसान को बुलाइए", end: "समाप्त",
    idle: "रुका हुआ", listening: "सुन रहा है", thinking: "सोच रहा है", speaking: "बोल रहा है",
    you: "आप", dwarpal: "द्वारपाल",
    connecting: "जुड़ रहा है।",
    lost: "कनेक्शन टूट गया। फिर से शुरू करने के लिए शुरू कीजिए दबाइए।",
    busy: "द्वारपाल अभी दूसरे लोगों के साथ व्यस्त है। एक मिनट बाद फिर कोशिश कीजिए।",
    expired: "इस बातचीत का समय पूरा हो गया। फिर से शुरू करने के लिए शुरू कीजिए दबाइए।",
    too_fast: "एक साथ बहुत संदेश आए। फिर से शुरू करने के लिए शुरू कीजिए दबाइए।",
    bad_message: "वह संदेश पढ़ा नहीं जा सका। कृपया फिर कोशिश कीजिए।",
    mic_denied: "बात करने के लिए माइक्रोफ़ोन चाहिए। ब्राउज़र सेटिंग में अनुमति दीजिए, फिर शुरू कीजिए दबाइए।",
    mic_missing: "कोई माइक्रोफ़ोन नहीं मिला। माइक्रोफ़ोन जोड़िए, फिर शुरू कीजिए दबाइए।",
    mic_lost: "माइक्रोफ़ोन ने काम करना बंद कर दिया। फिर से शुरू करने के लिए शुरू कीजिए दबाइए।",
    no_stt: "द्वारपाल अभी सुनने के लिए तैयार नहीं है। एक मिनट बाद फिर कोशिश कीजिए।",
    overloaded: "द्वारपाल अभी साथ नहीं दे पाया। कृपया फिर से कहिए।",
    internal: "हमारी ओर से कुछ गड़बड़ हुई। कृपया फिर से कहिए।",
  },
};
const GATES = ["door", "call", "vendor", "approve"];

const $ = (id) => document.getElementById(id);
const t = (key) => STRINGS[lang][key];

let lang = localStorage.getItem("lang") === "hi" ? "hi" : "en";
let gate = null;
let socket = null;
let status = "idle";
let problem = null;
let line = 0; // the line Dwarpal is saying now; 0 when quiet
let attempt = 0; // goes up with every Start or hang-up
let mouthCues = []; // for the sentence about to arrive

// ---------- language ----------

function setLang(next) {
  lang = next;
  localStorage.setItem("lang", lang);
  document.documentElement.lang = lang;
  for (const el of document.querySelectorAll("[data-i18n]")) el.textContent = t(el.dataset.i18n);
  for (const el of document.querySelectorAll("[data-i18n-label]")) el.setAttribute("aria-label", t(el.dataset.i18nLabel));
  for (const el of document.querySelectorAll("[data-lang]")) el.setAttribute("aria-pressed", el.dataset.lang === lang);
  if (gate) labelGate();
  setStatus(status);
  showProblem(problem);
  showSupport();
  setTitle();
  send({ type: "lang", lang });
}

function setTitle() {
  const heading = document.querySelector("main > section:not([hidden]) h1").textContent;
  document.title = location.hash.length > 1 ? `${heading} | Dwarpal` : "Dwarpal";
}

function labelGate() {
  $("gate-title").textContent = t(`${gate}Title`);
  $("gate-intro").textContent = t(`${gate}Intro`);
}

function showSupport() {
  const media = isSecureContext && !!navigator.mediaDevices?.getUserMedia;
  const checks = [
    ["secure", isSecureContext, "no"],
    ["mic", media, "no"],
    ["audio", "AudioContext" in window && "AudioWorkletNode" in window, "no"],
    ["socket", "WebSocket" in window, "noSocket"],
  ];
  $("support").replaceChildren(...checks.map(([name, ok, failure]) => {
    const item = document.createElement("li");
    item.dataset.ok = ok;
    const label = document.createElement("span");
    label.textContent = t(name);
    const result = document.createElement("strong");
    result.textContent = t(ok ? "yes" : failure);
    item.append(label, result);
    return item;
  }));
}

// ---------- screens ----------

function route() {
  const name = location.hash.slice(1);
  const screen = GATES.includes(name) ? "talk" : name === "resident" ? "resident" : "home";
  hangUp();
  gate = screen === "talk" ? name : null;
  for (const id of ["home", "talk", "resident"]) $(`screen-${id}`).hidden = id !== screen;
  const section = $(`screen-${screen}`);
  const slot = section.querySelector("[data-face-slot]");
  if (slot) mountFace(slot);
  if (gate) {
    labelGate();
    $("captions").replaceChildren();
  }
  showProblem(null);
  setTitle();
  scrollTo(0, 0);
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
  $("before").hidden = active;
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
    $("captions").querySelector(".dwarpal")?.remove();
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
    send({ type: "start", gate, lang });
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
    caption("dwarpal", text);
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
$("end").addEventListener("click", () => send({ type: "end" }));
// ---------- home ----------

$("face-check").addEventListener("click", async ({ target }) => {
  const { state, mood, mouth, speak: sample } = target.dataset;
  if (mood) setMood(mood);
  if (state || mouth) stopSpeaking();
  if (state) setStatus(state);
  if (mouth) setMouth(mouth);
  if (sample !== undefined) {
    setStatus("speaking");
    if (await speakTimed(t("faceSample"))) setStatus("idle");
  }
});

document.querySelector(".langs").addEventListener("click", ({ target }) => {
  if (target.dataset.lang) setLang(target.dataset.lang);
});
addEventListener("hashchange", () => {
  route();
  document.querySelector("main > section:not([hidden]) h1").focus();
});

setLang(lang);
route();
