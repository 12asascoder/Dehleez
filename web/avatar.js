// The face. CSS draws every pose of the eyes, brows and hand from data-state and data-mood;
// the mouth, jaw and the small head movements of speech are drawn here, frame by frame.
import { REST, SHAPES, cuesFromText, draw, poseAt } from "./mouth.js";

const face = document.getElementById("face").content.firstElementChild.cloneNode(true);
const part = Object.fromEntries([...face.querySelectorAll("[data-part]")].map((el) => [el.dataset.part, el]));
const reduced = matchMedia("(prefers-reduced-motion: reduce)");
const pause = (ms) => new Promise((done) => setTimeout(done, ms));

let track = null; // { cues, clock, loudness } while speaking
let held = null; // a shape held still, for checking the face
let speech = 0; // each new speech, or a stop, makes older ones give up
let pose = [...REST];
let smile = 1;
let nod = 0;
let before = 0;
let running = false;

export function mountFace(slot) {
  slot.append(face);
}

export function setMouth(shape) {
  held = shape;
  wake();
}

export function setState(state) {
  face.dataset.state = state;
}

export function setMood(mood) {
  face.dataset.mood = mood;
  wake();
}

// Follow these cues. clock() gives the ms position within them; loudness() is about 1 for
// normal speech and lets a quiet syllable open the mouth less than a loud one.
export function follow(cues, clock, loudness = () => 1) {
  track = { cues, clock, loudness };
  held = null;
  wake();
}

export function stopSpeaking() {
  speech++;
  track = null;
  held = null;
  wake();
}

// For when there is no audio. Resolves true if it was not interrupted.
export async function speakTimed(text) {
  stopSpeaking();
  const mine = speech;
  const cues = cuesFromText(text);
  const begun = performance.now();
  follow(cues, () => performance.now() - begun);
  await pause(cues.at(-1)[0] + 150);
  if (mine !== speech) return false;
  track = null;
  return true;
}

function wake() {
  if (running) return;
  running = true;
  before = performance.now();
  requestAnimationFrame(frame);
}

function frame(now) {
  const elapsed = Math.min(50, now - before);
  before = now;
  let target = held ? SHAPES[held].at : REST;
  let stress = 0;
  if (track && !reduced.matches) {
    const at = poseAt(track.cues, track.clock());
    target = [...at.pose];
    target[0] *= track.loudness();
    stress = at.stress;
  }
  // A light ease hides steps when speech starts, stops or is interrupted
  const ease = 1 - Math.exp(-elapsed / 14);
  let moved = 0;
  pose = pose.map((value, i) => {
    moved = Math.max(moved, Math.abs(target[i] - value));
    return value + (target[i] - value) * ease;
  });
  const wantedSmile = face.dataset.mood === "neutral" ? 1 : -0.9;
  smile += (wantedSmile - smile) * (1 - Math.exp(-elapsed / 120));
  nod += (stress - nod) * (1 - Math.exp(-elapsed / 110));

  const shape = draw(pose, smile);
  for (const name of ["upperLip", "lowerLip", "teeth", "teethLow", "tongue", "face", "shade", "shine"]) {
    part[name].setAttribute("d", shape[name]);
  }
  part.inner.setAttribute("d", shape.inner);
  part.cavity.setAttribute("d", shape.inner);
  part.moustache.setAttribute("transform", `translate(0 ${(-shape.lift * 0.45).toFixed(2)})`);
  const sway = track && !reduced.matches ? Math.sin(now / 900) * 0.9 : 0;
  part.nod.setAttribute("transform", `translate(0 ${(nod * 2.6).toFixed(2)}) rotate(${sway.toFixed(2)} 160 240)`);
  part.brows.setAttribute("transform", `translate(0 ${(-nod * 2.4).toFixed(2)})`);

  const settled = !track && moved < 0.002 && Math.abs(wantedSmile - smile) < 0.01 && nod < 0.01;
  running = !settled;
  if (running) requestAnimationFrame(frame);
}

(async function blink() {
  for (;;) {
    await pause(1800 + Math.random() * 3600);
    if (reduced.matches) continue;
    face.classList.add("blink");
    await pause(110);
    face.classList.remove("blink");
  }
})();

wake();
