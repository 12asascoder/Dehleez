// The demo on the project page. docs/make-demo.py asked the real gates what they answer on every
// path and recorded the voice; here a tap follows one of those paths.
import * as audio from "./audio.js";
import { speakTimed } from "./avatar.js";
import { alertCard, remaining } from "./resident.js";

const $ = (id) => document.getElementById(id);
const pause = (ms) => new Promise((done) => setTimeout(done, ms));
const books = {}; // by language
const sounds = new Map(); // decoded sentences

let walk = null;
let cues = {};
let node = null;
let items = "";
let began = 0; // when the resident got the current alert
let ui = null;
let words = (key) => key;
let turn = 0; // goes up with every tap, so that a new one interrupts the last

async function get(path) {
  const response = await fetch(`demo/${path}`);
  if (!response.ok) throw new Error(response.status);
  return response;
}

function sound(id) {
  if (!sounds.has(id)) {
    const loading = get(`${id}.m4a`).then((r) => r.arrayBuffer()).then(audio.decode);
    loading.catch(() => sounds.delete(id)); // try again next time
    sounds.set(id, loading);
  }
  return sounds.get(id);
}

export async function start(gate, lang, callbacks, t) {
  ui = callbacks;
  words = t;
  const mine = ++turn;
  const { stopped } = ui;
  books[lang] ??= await get(`${lang}.json`).then((r) => r.json());
  if (stopped() || mine !== turn) return;
  walk = books[lang].gates[gate];
  cues = books[lang].cues;
  items = "";
  $("demo").hidden = false;
  ui.active(true);
  enter(walk.first);
  await speak(walk.open, mine);
}

export function reset() {
  turn++;
  walk = node = null;
  $("demo").hidden = true;
}

// Follow one path: the visitor's words or the resident's tap, then what Dehleez answers
async function follow(edge) {
  const mine = ++turn;
  if (edge.text) {
    const said = edge.text.split(" ");
    for (let i = 1; i <= said.length; i++) {
      ui.partial(said.slice(0, i).join(" "));
      await pause(110);
      if (mine !== turn) return;
    }
    ui.heard(edge.text);
    await pause(450);
    if (mine !== turn) return;
  }
  enter(edge.to);
  if (edge.reply) await speak(edge.reply, mine);
}

async function speak(reply, mine) {
  ui.say(reply.text, reply.mood);
  let heard = false;
  if (audio.canPlay()) {
    try {
      for (const id of reply.audio) {
        const buffer = await sound(id);
        if (mine !== turn) return;
        audio.queue(buffer, cues[id]);
      }
      heard = true;
      await audio.playedOut();
    } catch {
      if (mine !== turn) return;
    }
  }
  if (!heard) await speakTimed(reply.text); // the captions still work without sound
  if (mine === turn) ui.quiet();
}

function enter(index) {
  node = walk.nodes[index];
  for (const { reply } of [...node.say, ...node.tap]) reply?.audio.forEach((id) => sound(id).catch(() => {}));

  $("say").replaceChildren(...node.say.map((edge) => {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = edge.text;
    button.addEventListener("click", () => follow(edge));
    return button;
  }));
  $("say-title").hidden = !node.say.length;
  ui.active(!node.done);
  $("start").textContent = words(node.done ? "again" : "play");

  const now = JSON.stringify(node.items);
  if (now !== items) {
    if (items && node.items.some((item) => item.waiting)) navigator.vibrate?.(200);
    items = now;
    began = Date.now() / 1000;
  }
  drawPhone();
  if (!document.activeElement || document.activeElement === document.body) {
    (node.done ? $("start") : $("say-title")).focus({ preventScroll: true });
  }
}

function drawPhone() {
  const taps = node.tap.map((edge) => edge.tap);
  $("demo-empty").hidden = node.items.length > 0;
  // What needs a decision goes on top, and a review comes before the payment that waits for it
  const open = (item) => Math.max(0, ...taps.filter((tap) => tap.id === item.id).map((tap) => (tap.type === "review" ? 2 : 1)));
  const shown = [...node.items].reverse().sort((a, b) => open(b) - open(a));
  $("demo-items").replaceChildren(...shown.map((item) => alertCard(
    { ...item, created: began, expires: item.expires && began + 120 },
    (message) => follow(node.tap.find(({ tap }) => ["type", "id", "answer", "accept", "approve"].every((key) => tap[key] === message[key]))),
    taps,
  )));
  tick();
}

const late = () => node?.tap.find(({ tap }) => tap.type === "timeout");

function tick() {
  const edge = late();
  $("late").hidden = !edge;
  if (!edge) return;
  const left = began + edge.tap.after - Date.now() / 1000;
  if (left <= 0) {
    follow(edge);
    return;
  }
  $("late").textContent = words("late").replace("{time}", remaining(left));
  const waiting = node.items.find((item) => item.state === "awaiting");
  const state = waiting && $("demo-items").querySelector(`[data-id="${waiting.id}"] .state`);
  if (state) state.textContent = words("s_awaiting").replace("{time}", remaining(left));
}
setInterval(tick, 1000);
$("late").addEventListener("click", () => follow(late()));
