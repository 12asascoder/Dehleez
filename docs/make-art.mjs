// Makes the recorded conversations for the GitHub Pages site and the animated pictures for the
// README. The words come from the real door gate, the voice from Piper, the lips from mouth.js.
// Run after changing any of them:  node docs/make-art.mjs [path to the venv's python]
import { execFileSync } from "node:child_process";
import { readFileSync, writeFileSync } from "node:fs";
import { homedir } from "node:os";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("..", import.meta.url));
const python = process.argv[2] ?? `${homedir()}/.venvs/dehleez/bin/python`;
const source = readFileSync(`${root}web/mouth.js`, "utf8");
const { poseAt, draw } = await import(`data:text/javascript,${encodeURIComponent(source)}`);

// ---------- the conversations ----------

const samples = JSON.parse(execFileSync(python, ["-c", `
import base64, json, tempfile
from pathlib import Path
from server import config
config.DB_PATH = Path(tempfile.mkdtemp()) / "sample.db"
from server import tts
from server.gates.door import Door
from server.understand import by_rules
tts.load()

def spoken(reply, lang):
    text, sentences = reply.text(lang), []
    for sentence in tts.sentences(text):
        pcm, cues = tts._run(sentence, lang)
        sentences.append({"pcm": base64.b64encode(pcm).decode(), "cues": cues})
    return {"who": "dehleez", "text": text, "mood": reply.mood, "rate": tts.rate(lang), "sentences": sentences}

out = {}
for lang, said in {
    "en": ["I'm Asha, with a parcel from Blue Dart.", "Yes.", "No, thank you."],
    "hi": ["मेरा नाम आशा है, अमेज़न से पार्सल है।", "हाँ जी।", "नहीं, धन्यवाद।"],
}.items():
    gate = Door()
    lines = [spoken(gate.open(), lang)]
    for text in said:
        reply = gate.apply(by_rules(text, gate.expects), text)
        lines += [{"who": "you", "text": text}, spoken(reply, lang)]
    assert reply.done, "the sample conversation must reach its end"
    out[lang] = lines
print(json.dumps(out))
`], { cwd: root, encoding: "utf8", maxBuffer: 2 ** 26 }));
for (const [lang, lines] of Object.entries(samples)) writeFileSync(`${root}docs/sample-${lang}.json`, JSON.stringify(lines));

const THINK = 700; // Dehleez answers about this long after the visitor stops
let clock = 500;
const scene = samples.en;
const cues = [[0, "sil", 0]];
const parts = []; // { state, from, to, line }
for (const line of scene) {
  const from = clock;
  if (line.who === "dehleez") {
    for (const { pcm, cues: mouth } of line.sentences) {
      cues.push(...mouth.map(([ms, shape, stress]) => [clock + ms, shape, stress]));
      clock += (Buffer.byteLength(pcm, "base64") / 2 / line.rate) * 1000 + 120;
    }
    parts.push({ state: "speaking", from, to: clock, line });
    clock += 250;
  } else {
    clock += 700 + line.text.length * 42;
    parts.push({ state: "listening", from, to: clock, line });
    parts.push({ state: "thinking", from: clock, to: clock + THINK, line });
    clock += THINK;
  }
}
const total = Math.round(clock + 1600);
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
    .replace('class="face"', 'x="582" y="196" width="246" height="262"').replace(/ role="img"| aria-label="[^"]*"/g, "");
}

const palette = `
    .ink { fill: #140b07 } .dark { fill: #102c28 } .rust { fill: #9b3823 } .soft { fill: #43524c }
    .sans { font-family: -apple-system, "Segoe UI", "Helvetica Neue", Arial, sans-serif }
    .serif { font-family: "Times New Roman", Times, serif }`;

// Break a line of text to fit the picture
function wrap(text, width) {
  const lines = [""];
  for (const word of text.split(" ")) {
    if ((lines.at(-1) + word).length > width) lines.push("");
    lines[lines.length - 1] += `${word} `;
  }
  return lines.map((line) => line.trim());
}

// ---------- picture 1: a conversation at the gate ----------

// GitHub shows an SVG as a picture, which cannot load other files, so the gate goes inside it.
const gate = readFileSync(`${root}web/gate.webp`).toString("base64");
const DOOR = { x: 573.5, y: 170.6, w: 232.7, h: 290 }; // the opening in the picture, at 960 x 540

function leaf(right) {
  const { x, y, w, h } = DOOR;
  const half = w / 2;
  const studs = [0, 1, 2, 3, 4].flatMap((row) => [0, 1, 2].map((col) =>
    `<circle cx="${half * (0.27 + col * 0.24)}" cy="${h * (0.32 + row * 0.14)}" r="2.4" fill="#f3cf72"/>`)).join("");
  const outline = (d) => `M${d} ${h - d}V${h * 0.4}C${d} ${h * 0.16} ${half * 0.5} ${d} ${half - d} ${d}V${h - d}Z`;
  // Both doors swing on their outer edge: open after a moment, shut again as the loop ends
  const swing = `<animateTransform attributeName="transform" type="scale" dur="${dur}" repeatCount="indefinite" calcMode="spline" values="1 1;.12 1;.12 1;1 1" keyTimes="0;${at(900)};${at(total - 700)};1" keySplines=".3 0 .2 1;0 0 1 1;.3 0 .2 1"/>`;
  return `<g transform="translate(${right ? x + w : x} ${y})${right ? " scale(-1 1)" : ""}"><g transform="scale(.12 1)">${swing}
    <path d="${outline(0)}" fill="url(#leaf)" stroke="#e4af55" stroke-width="2"/><path d="${outline(9)}" fill="none" stroke="#d3994f" stroke-width="1.5"/>${studs}
    <circle cx="${half - 13}" cy="${h * 0.6}" r="7" fill="#eda94b" stroke="#79350c"/></g></g>`;
}

function hero() {
  const label = { speaking: "Speaking", listening: "Listening", thinking: "Thinking" };
  const states = Object.keys(label).map((state) => {
    const spans = parts.filter((p) => p.state === state).map((p) => [p.from, p.to]);
    return `<g opacity="0">${shown(spans, true)}<circle cx="66" cy="331" r="6" fill="${state === "listening" ? "#215148" : "#c3702c"}"/><text x="82" y="337" font-size="16" font-weight="600" class="sans dark">${label[state]}</text></g>`;
  }).join("");
  const captions = scene.map((line) => {
    const part = parts.find((p) => p.line === line);
    const until = line === scene.at(-1) ? total - 300 : line.who === "you" ? part.to + THINK : part.to + 250;
    return `<g opacity="0">${shown([[part.from, until]], true)}<text x="58" y="374" font-size="14" font-weight="600" class="sans ${line.who === "you" ? "rust" : "soft"}">${line.who === "you" ? "Visitor" : "Dehleez"}</text>`
      + wrap(line.text, 36).map((row, i) => `<text x="58" y="${402 + i * 28}" font-size="21" class="sans dark">${row}</text>`).join("") + "</g>";
  }).join("");
  const bars = `<g opacity="0">${shown(parts.filter((p) => p.state === "listening").map((p) => [p.from, p.to]), true)}${
    Array.from({ length: 14 }, (_, i) => {
      const heights = [0, 1, 2, 3, 4].map((k) => 5 + Math.round(20 * Math.abs(Math.sin(i * 1.7 + k * 2.3))));
      heights.push(heights[0]);
      return `<rect x="${172 + i * 9}" width="4" rx="2" fill="#215148" y="321" height="20">${["height", "y"].map((name) =>
        `<animate attributeName="${name}" dur="0.9s" repeatCount="indefinite" values="${heights.map((h) => (name === "y" ? 331 - h / 2 : h)).join(";")}"/>`).join("")}</rect>`;
    }).join("")}</g>`;
  const sparks = Array.from({ length: 12 }, (_, i) => {
    const x = DOOR.x + ((i * 83) % 260) - 14;
    const begin = `-${(i * 0.53).toFixed(2)}s`;
    return `<circle cx="${x}" cy="450" r="${1.4 + (i % 3) * 0.5}" fill="#ffe3a0" opacity="0"><animate attributeName="opacity" dur="6s" begin="${begin}" repeatCount="indefinite" values="0;.95;.8;0"/><animateTransform attributeName="transform" type="translate" dur="6s" begin="${begin}" repeatCount="indefinite" values="0 0;24 -190"/></circle>`;
  }).join("");
  const { x, y, w, h } = DOOR;
  const opening = `M${x} ${y + h}V${y + h * 0.4}A${w / 2} ${h * 0.4} 0 0 1 ${x + w} ${y + h * 0.4}V${y + h}Z`;
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 540" role="img" aria-label="Two green doors open in a carved arch at sunset. Dehleez, a doorkeeper with a red turban, greets a courier, repeats the details and saves a message for the resident.">
  <style>${palette}
${faceCss.replace(/\.blink[^}]*}\n/g, "")}    .lids { transition: none; animation: blink 4.3s linear infinite }
    @keyframes blink { 0%, 94%, 100% { transform: none } 96%, 97.5% { transform: translateY(29px) } }
    @keyframes breathe { 50% { transform: scaleY(1.015) } }
  </style>
  <defs><linearGradient id="leaf"><stop stop-color="#092b24"/><stop offset=".5" stop-color="#266556"/><stop offset="1" stop-color="#083630"/></linearGradient>
  <clipPath id="arch"><path d="${opening}"/></clipPath><clipPath id="page"><rect width="960" height="540" rx="20"/></clipPath></defs>
  <g clip-path="url(#page)"><image href="data:image/webp;base64,${gate}" width="960" height="540" preserveAspectRatio="none"/>
  <g clip-path="url(#arch)">${face(true)}</g>
  ${leaf(false)}${leaf(true)}${sparks}
  <text x="56" y="128" font-size="66" letter-spacing="-3.4" class="serif dark">One doorkeeper.</text>
  <text x="56" y="194" font-size="66" letter-spacing="-3" font-style="italic" class="serif rust">Four gates.</text>
  <text x="58" y="238" font-size="18" class="sans soft">Dehleez, the AI doorkeeper you simply talk to.</text>
  <rect x="38" y="298" width="430" height="176" rx="20" fill="#fff7e9" fill-opacity=".86"/>
  ${states}${bars}${captions}</g>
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
    return `<rect fill="#173f39" stroke="#b48747" stroke-width="2" x="${x(i)}" y="70" width="${w}" height="76" rx="10"/>
  <rect fill="none" stroke="#ffdc98" stroke-width="3" x="${x(i)}" y="70" width="${w}" height="76" rx="10" opacity="0"><animate attributeName="opacity" dur="${period}s" repeatCount="indefinite" values="0;0;1;1;0;0" keyTimes="${times.join(";")}"/></rect>
  <text x="${x(i) + w / 2}" y="104" font-size="17" font-weight="700" text-anchor="middle" class="sans" fill="#fffaef">${name}</text>
  <text x="${x(i) + w / 2}" y="127" font-size="12.5" text-anchor="middle" class="sans" fill="#c9d6cf">${note}</text>`;
  }).join("\n  ");
  const wires = steps.slice(1).map((_, i) => `<path fill="none" stroke="#b48747" stroke-width="3" d="M${x(i) + w} 108h20"/>`).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 960 240" role="img" aria-label="One spoken turn: microphone, Silero VAD, Whisper, rules, Piper, lips. A small language model helps the rules with unusual phrasing.">
  <style>${palette}</style>
  <rect fill="#0d302c" width="960" height="240" rx="18"/>
  <text x="16" y="38" font-size="17" font-weight="700" class="sans" fill="#fffaef">One spoken turn</text>
  <text x="944" y="38" font-size="14" text-anchor="end" class="sans" fill="#c9d6cf">everything between the microphone and the lips runs on your own server</text>
  ${wires}
  ${boxes}
  <path fill="none" stroke="#b48747" stroke-width="3" stroke-dasharray="6 6" d="M${x(3) + w / 2} 146v28"><animate attributeName="stroke-dashoffset" dur="1s" repeatCount="indefinite" values="0;-12"/></path>
  <rect fill="#173f39" stroke="#b48747" stroke-width="2" x="${x(3) - 74}" y="174" width="${w + 148}" height="46" rx="10"/>
  <text x="${x(3) + w / 2}" y="202" font-size="14" text-anchor="middle" class="sans" fill="#fffaef">Small language model: helps, never decides</text>
  <circle r="6" fill="#d9a93f"><animateMotion dur="${period}s" repeatCount="indefinite" path="M16 70H944"/></circle>
</svg>
`;
}

writeFileSync(`${root}docs/dehleez.svg`, hero());
writeFileSync(`${root}docs/how-it-works.svg`, flow());
console.log(`Drawn: ${dur} loop`);
