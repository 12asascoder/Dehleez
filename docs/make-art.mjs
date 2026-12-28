// Draws the animated pictures in the README from the real face, mouth and voice.
// Run after changing the face:  node docs/make-art.mjs [path to the venv's python]
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const python = process.argv[2] ?? `${homedir()}/.venvs/dwarpal/bin/python`;
const source = readFileSync(`${root}web/mouth.js`, "utf8");
const { poseAt, draw } = await import(`data:text/javascript,${encodeURIComponent(source)}`);

// ---------- the conversation: what the door gate really says ----------

const scene = [
  { who: "dwarpal", lang: "en", text: "Welcome. I am Dwarpal, an AI doorkeeper. May I have your name?" },
  { who: "you", text: "I'm Asha, with a parcel from Blue Dart.", ms: 2300 },
  { who: "dwarpal", lang: "en", text: "Asha, with a delivery from Blue Dart. Is that right?" },
  { who: "you", text: "हाँ जी।", ms: 1300 },
  { who: "dwarpal", lang: "hi", text: "धन्यवाद। मैंने यह निवासी के लिए सहेज लिया है।" },
];
const voices = JSON.parse(execFileSync(python, ["-c", `
import json, sys
from server import tts
tts.load()
out = []
for lang, text in json.loads(sys.argv[1]):
    at, cues = 0, []
    for sentence in tts.sentences(text):
        pcm, mouth = tts._run(sentence, lang)
        cues += [(at + ms, shape, stress) for ms, shape, stress in mouth]
        at += len(pcm) / 2 / tts.rate(lang) * 1000 + 120
    out.append((round(at), cues))
print(json.dumps(out))
`, JSON.stringify(scene.filter((l) => l.lang).map((l) => [l.lang, l.text]))], { cwd: root, encoding: "utf8" }));

const THINK = 700; // Dwarpal answers about this long after the visitor stops
let clock = 500;
const cues = [[0, "sil", 0]];
const parts = []; // { state, from, to, line }
for (const line of scene) {
  const from = clock;
  if (line.who === "dwarpal") {
    const [length, mouth] = voices.shift();
    cues.push(...mouth.map(([ms, shape, stress]) => [from + ms, shape, stress]));
    clock += length;
    parts.push({ state: "speaking", from, to: clock, line });
    clock += 250;
  } else {
    clock += line.ms;
    parts.push({ state: "listening", from, to: clock, line });
    parts.push({ state: "thinking", from: clock, to: clock + THINK, line });
    clock += THINK;
  }
}
const total = clock + 1600;
const dur = `${(total / 1000).toFixed(2)}s`;
const at = (ms) => (ms / total).toFixed(4);

// ---------- helpers ----------

const loop = (attribute, values, extra = "") =>
  `<animate attributeName="${attribute}" dur="${dur}" repeatCount="indefinite" values="${values.join(";")}"${extra}/>`;

// Visible only between the given times
function shown(spans, animated) {
  if (!animated) return "";
  const steps = [[0, 0]];
  for (const [from, to] of spans) steps.push([from, 1], [to, 0]);
  if (steps[1][0] === 0) steps.shift();
  return loop("opacity", steps.map((s) => s[1]), ` calcMode="discrete" keyTimes="${steps.map((s) => at(s[0])).join(";")}"`);
}

const page = readFileSync(`${root}web/index.html`, "utf8");
const css = readFileSync(`${root}web/styles.css`, "utf8");
const faceCss = css.slice(css.indexOf("/* ---------- the face"), css.indexOf("[data-state=\"listening\"] .head"))
  .replace(/\[data-mood[^}]*}\n/g, "").replace(/\.head, \.brow[^}]*}\n/, "");

function face(animated) {
  const FRAME = 60;
  const frames = [];
  for (let t = 0; t <= total; t += FRAME) frames.push(poseAt(cues, t));
  const still = animated ? frames[0] : poseAt([[0, "EH", 0]], 0);
  const drawn = (animated ? frames : [still]).map(({ pose }) => draw(pose, 1));
  const short = (path) => path.replace(/(\d+\.\d)\d/g, "$1");
  let svg = page.slice(page.indexOf('<svg class="face"'), page.indexOf("</svg>") + 6);
  const names = { inner: "inner", cavity: "inner" };
  svg = svg.replace(/<path([^>]*)data-part="(\w+)"([^>]*)\/>/g, (_, before, part, after) => {
    const paths = drawn.map((shape) => short(shape[names[part] ?? part]));
    return `<path${before}${after} d="${paths[0]}">${animated ? loop("d", paths) : ""}</path>`;
  });
  if (animated) {
    let nod = 0;
    const nods = frames.map(({ stress }, i) => {
      nod += (stress - nod) * 0.42;
      const listening = parts.some((p) => p.state === "listening" && i * FRAME > p.from && i * FRAME < p.to);
      return [nod * 2.6, listening ? 3 : 0];
    });
    let tilt = 0;
    const move = (values, type) => `<animateTransform attributeName="transform" type="${type}" additive="sum" dur="${dur}" repeatCount="indefinite" values="${values.join(";")}"/>`;
    svg = svg.replace('<g data-part="nod">', `<g>${move(nods.map(([y]) => `0 ${y.toFixed(1)}`), "translate")}${move(nods.map(([, want]) => {
      tilt += (want - tilt) * 0.2;
      return `${tilt.toFixed(2)} 160 240`;
    }), "rotate")}`);
    let glance = 0;
    svg = svg.replace('<g class="pupils">', `<g>${move(frames.map((_, i) => {
      const thinking = parts.some((p) => p.state === "thinking" && i * FRAME > p.from && i * FRAME < p.to);
      glance += ((thinking ? 1 : 0) - glance) * 0.45;
      return `${(glance * 6).toFixed(1)} ${(-glance * 4).toFixed(1)}`;
    }), "translate")}`);
  }
  return svg.replace(/<g class="hand">[\s\S]*?<\/g>/, "").replace(/ data-\w+="[^"]*"/g, "")
    .replace('class="face"', 'x="52" y="34" width="336" height="357"').replace(/ role="img"| aria-label="[^"]*"/g, "");
}

const palette = `
    .ground { fill: #e6eeea } .niche { fill: #b9d3ca } .ink-text { fill: #10231f } .muted { fill: #47605a }
    .accent { fill: #0a5a57 } .panel { fill: #f8fbf9; stroke: #a9beb6 } .edge { fill: none; stroke: #b5832a }
    .wire { fill: none; stroke: #a9beb6 }
    text { font-family: system-ui, -apple-system, "Segoe UI", "Noto Sans", "Noto Sans Devanagari", "Nirmala UI", sans-serif }
    @media (prefers-color-scheme: dark) {
      .ground { fill: #0c1917 } .niche { fill: #1f4841 } .ink-text { fill: #e9f3ef } .muted { fill: #a3bcb4 }
      .accent { fill: #7fd1c4 } .panel { fill: #142622; stroke: #3d5851 } .edge { stroke: #d3a349 } .wire { stroke: #3d5851 }
    }`;

// Break a line of text to fit the picture
function wrap(text, width) {
  const lines = [""];
  for (const word of text.split(" ")) {
    if ((lines.at(-1) + word).length > width) lines.push("");
    lines[lines.length - 1] += `${word} `;
  }
  return lines.map((line) => line.trim());
}

// ---------- picture 1: a conversation at the door ----------

function hero(animated) {
  const label = { speaking: "Speaking", listening: "Listening", thinking: "Thinking" };
  const states = Object.keys(label).map((state) => {
    const spans = parts.filter((p) => p.state === state).map((p) => [p.from, p.to]);
    if (!animated && state !== "speaking") return "";
    return `<g>${shown(spans, animated)}<circle cx="478" cy="196" r="7" class="${state === "listening" ? "accent" : ""}" ${state === "listening" ? "" : 'fill="#d9a93f"'}/><text x="496" y="202" font-size="18" font-weight="700" class="ink-text">${label[state]}</text></g>`;
  }).join("");
  const captions = scene.map((line) => {
    if (!animated && line !== scene[0]) return "";
    const part = parts.find((p) => p.line === line);
    const until = line.who === "you" ? part.to + THINK : part.to + 250;
    const last = line === scene.at(-1) ? total : until;
    const size = line.who === "you" ? 23 : 26;
    return `<g>${shown([[part.from, last]], animated)}<text x="470" y="248" font-size="15" font-weight="700" class="${line.who === "you" ? "accent" : "muted"}">${line.who === "you" ? "Visitor" : "Dwarpal"}</text>`
      + wrap(line.text, 38).map((row, i) => `<text x="470" y="${282 + i * 36}" font-size="${size}" class="ink-text">${row}</text>`).join("") + "</g>";
  }).join("");
  const bars = animated ? `<g>${shown(parts.filter((p) => p.state === "listening").map((p) => [p.from, p.to]), true)}${
    Array.from({ length: 14 }, (_, i) => {
      const heights = [0, 1, 2, 3, 4].map((k) => 6 + Math.round(26 * Math.abs(Math.sin(i * 1.7 + k * 2.3))));
      heights.push(heights[0]);
      return `<rect x="${610 + i * 11}" width="5" rx="2.5" class="accent" y="180" height="20"><animate attributeName="height" dur="0.9s" repeatCount="indefinite" values="${heights.join(";")}"/><animate attributeName="y" dur="0.9s" repeatCount="indefinite" values="${heights.map((h) => 196 - h / 2).join(";")}"/></rect>`;
    }).join("")}</g>` : "";
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 430" role="img" aria-label="Dwarpal, a cartoon doorkeeper with a red turban, greets a visitor, listens, and saves a message for the resident">
  <style>${palette}
${faceCss.replace(/\.blink[^}]*}\n/g, "")}    .lids { transition: none; ${animated ? "animation: blink 4.3s linear infinite;" : ""} }
    @keyframes blink { 0%, 94%, 100% { transform: none } 96%, 97.5% { transform: translateY(29px) } }
    @keyframes breathe { 50% { transform: scaleY(1.015) } }
  </style>
  <rect class="ground" width="960" height="430" rx="18"/>
  <clipPath id="arch"><path d="M52 391V196a168 152 0 0 1 336 0V391z"/></clipPath>
  <path class="niche" d="M52 391V196a168 152 0 0 1 336 0V391z"/>
  <g clip-path="url(#arch)">${face(animated)}</g>
  <path class="edge" stroke-width="5" d="M52 391V196a168 152 0 0 1 336 0V391z"/>
  <text x="468" y="92" font-size="54" font-weight="800" class="ink-text">Dwarpal</text>
  <text x="690" y="90" font-size="34" class="muted">द्वारपाल</text>
  <text x="470" y="132" font-size="20" class="muted">The AI doorkeeper you simply talk to.</text>
  ${states}${bars}${captions}
</svg>
`;
}

// ---------- picture 2: how one spoken turn travels ----------

function flow() {
  const steps = [
    ["Microphone", "in the browser"], ["Silero VAD", "are they talking?"], ["Whisper", "speech to text"],
    ["Rules", "decide everything"], ["Piper", "text to speech"], ["Lips", "timed to each sound"],
  ];
  const w = 138;
  const x = (i) => 16 + i * (w + 20);
  const period = 6;
  const boxes = steps.map(([name, note], i) => {
    const on = i / steps.length;
    const glow = [on, Math.min(1, on + 0.02), Math.min(1, on + 0.14), Math.min(1, on + 0.17)];
    const times = [0, ...glow, 1].map((v) => v.toFixed(3));
    return `<rect class="panel" stroke-width="2" x="${x(i)}" y="70" width="${w}" height="76" rx="10"/>
  <rect fill="none" stroke="#d9a93f" stroke-width="3" x="${x(i)}" y="70" width="${w}" height="76" rx="10" opacity="0"><animate attributeName="opacity" dur="${period}s" repeatCount="indefinite" values="0;0;1;1;0;0" keyTimes="${times.join(";")}"/></rect>
  <text x="${x(i) + w / 2}" y="104" font-size="17" font-weight="700" text-anchor="middle" class="ink-text">${name}</text>
  <text x="${x(i) + w / 2}" y="127" font-size="12.5" text-anchor="middle" class="muted">${note}</text>`;
  }).join("\n  ");
  const wires = steps.slice(1).map((_, i) => `<path class="wire" stroke-width="3" d="M${x(i) + w} 108h20"/>`).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 240" role="img" aria-label="One spoken turn: microphone, Silero VAD, Whisper, rules, Piper, lips. A small language model helps the rules with unusual phrasing.">
  <style>${palette}</style>
  <rect class="ground" width="960" height="240" rx="18"/>
  <text x="16" y="38" font-size="17" font-weight="700" class="ink-text">One spoken turn</text>
  <text x="944" y="38" font-size="14" text-anchor="end" class="muted">everything between the microphone and the lips runs on your own server</text>
  ${wires}
  ${boxes}
  <path class="wire" stroke-width="3" stroke-dasharray="6 6" d="M${x(3) + w / 2} 146v28"><animate attributeName="stroke-dashoffset" dur="1s" repeatCount="indefinite" values="0;-12"/></path>
  <rect class="panel" stroke-width="2" x="${x(3) - 74}" y="174" width="${w + 148}" height="46" rx="10"/>
  <text x="${x(3) + w / 2}" y="202" font-size="14" text-anchor="middle" class="ink-text">Small language model: helps, never decides</text>
  <circle r="6" fill="#d9a93f"><animateMotion dur="${period}s" repeatCount="indefinite" path="M16 70H944"/></circle>
</svg>
`;
}

writeFileSync(`${root}docs/dwarpal.svg`, hero(true));
writeFileSync(`${root}docs/dwarpal-still.svg`, hero(false));
writeFileSync(`${root}docs/how-it-works.svg`, flow());
console.log(`Drawn: ${dur} loop`);
