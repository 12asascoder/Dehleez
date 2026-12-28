// Lip sync. Speech arrives as cues: [start in ms, mouth shape, stressed]. Real mouths never
// snap between shapes, so every frame blends all nearby cues. Each shape states how strongly
// it insists on each part of the mouth: "p" must close the lips, whatever surrounds it,
// while "k" is happy with whatever the vowels next to it are doing.

//            jaw   wide  upper lower press tuck tongue
export const SHAPES = {
  sil: { at: [0.00, 0.00, 0.0, 0.0, 0.0, 0.0, 0.0], pull: [1.2, 0.8, 1, 1, 0.5, 1, 1] },
  PP:  { at: [0.00, 0.00, 0.0, 0.0, 1.0, 0.0, 0.0], pull: [9, 0.3, 6, 6, 14, 4, 1] },
  FF:  { at: [0.10, 0.10, 0.7, 0.0, 0.0, 1.0, 0.0], pull: [6, 0.4, 5, 5, 4, 12, 1] },
  TH:  { at: [0.20, 0.10, 0.4, 0.4, 0.0, 0.0, 1.0], pull: [3, 0.5, 2, 2, 1, 2, 8] },
  DD:  { at: [0.20, 0.15, 0.4, 0.3, 0.0, 0.0, 0.8], pull: [1.4, 0.3, 1, 1, 1, 1, 5] },
  KK:  { at: [0.28, 0.05, 0.2, 0.2, 0.0, 0.0, 0.1], pull: [0.7, 0.2, 0.5, 0.5, 1, 1, 1] },
  CH:  { at: [0.16, -0.65, 0.9, 0.9, 0.0, 0.0, 0.3], pull: [3, 3, 4, 4, 1, 1, 2] },
  SS:  { at: [0.08, 0.40, 0.8, 0.7, 0.0, 0.0, 0.3], pull: [4, 1, 3, 3, 1, 1, 2] },
  RR:  { at: [0.22, -0.40, 0.4, 0.4, 0.0, 0.0, 0.3], pull: [1.5, 1.6, 1, 1, 1, 1, 1] },
  AA:  { at: [1.00, 0.10, 0.5, 0.4, 0.0, 0.0, 0.0], pull: [1.6, 0.8, 1, 1, 2.5, 2, 1] },
  EH:  { at: [0.58, 0.45, 0.5, 0.4, 0.0, 0.0, 0.1], pull: [1.4, 1, 1, 1, 2.5, 2, 1] },
  AX:  { at: [0.40, 0.05, 0.3, 0.2, 0.0, 0.0, 0.1], pull: [0.9, 0.4, 0.7, 0.7, 2.5, 2, 1] },
  EE:  { at: [0.24, 1.00, 0.6, 0.4, 0.0, 0.0, 0.4], pull: [1.5, 2, 1.5, 1.5, 2.5, 2, 1] },
  OH:  { at: [0.66, -0.70, 0.3, 0.3, 0.0, 0.0, 0.0], pull: [1.6, 2.6, 1, 1, 2.5, 2, 1] },
  OO:  { at: [0.26, -1.00, 0.2, 0.2, 0.0, 0.0, 0.0], pull: [2, 3.4, 1, 1, 2.5, 2, 1] },
};
const PARTS = 7;
// How far, in ms, a shape spreads into its neighbours. Lip closures snap shut and release;
// rounding starts early and lingers.
const REACH = { PP: 14, FF: 16, SS: 22, CH: 32, OO: 52, OH: 46, sil: 30 };
const USUAL_REACH = 36;
const LEAD = 30; // ms: lips form a sound slightly before it is heard
const REST = SHAPES.sil.at;

const LETTERS = [
  ["PP", /[mbpमबपभफंँ]/i], ["FF", /[fvव]/i], ["CH", /[jcqचछजझशष]/i], ["SS", /[szसज़]/i],
  ["KK", /[kghकखगघह]/i], ["RR", /[rर]/i], ["DD", /[tdnlतथदधनलटठडढण]/i],
  ["EE", /[iyइईिीय]/i], ["EH", /[eएऐेै]/i], ["OO", /[uwउऊुू]/i], ["OH", /[oओऔोौ]/i], ["AA", /[aअआा]/i],
];

// Without a voice there are no sound timings, so estimate them from the spelling.
export function cuesFromText(text) {
  const cues = [];
  let at = 0;
  for (const char of text) {
    if (/[.,?!।]/.test(char)) {
      cues.push([at, "sil", 0]);
      at += 260;
      continue;
    }
    const shape = LETTERS.find(([, letters]) => letters.test(char))?.[0];
    if (shape) cues.push([at, shape, 0]);
    at += shape ? 72 : 30;
  }
  cues.push([at, "sil", 0]);
  return cues;
}

// The blended mouth at time t, and how much stress is near it (0 to 1).
export function poseAt(cues, t) {
  t += LEAD;
  const sum = new Array(PARTS).fill(0);
  const total = new Array(PARTS).fill(1e-9);
  let stress = 0;
  for (let i = 0; i < cues.length; i++) {
    const [start, name, stressed] = cues[i];
    const end = cues[i + 1]?.[0] ?? Infinity;
    const away = t < start ? start - t : t > end ? t - end : 0;
    if (away > 260) continue;
    const near = Math.exp(-((away / (REACH[name] ?? USUAL_REACH)) ** 2));
    const { at, pull } = SHAPES[name];
    for (let p = 0; p < PARTS; p++) {
      sum[p] += near * pull[p] * at[p];
      total[p] += near * pull[p];
    }
    if (stressed) stress = Math.max(stress, Math.exp(-away / 90));
  }
  return { pose: sum.map((value, p) => value / total[p]), stress };
}

// ---------- drawing ----------

const X = 160;
const Y = 211;
const n = (value) => value.toFixed(2);

// Everything that depends on the mouth, as SVG path data. `smile` is -1 to 1.
export function draw([jaw, wide, upper, lower, press, tuck, tongue], smile) {
  const sealed = Math.min(1, press * 1.35);
  const half = 21 + wide * (wide > 0 ? 6 : 10); // half the mouth's width
  const open = jaw * 25 * (1 - sealed) * (1 - 0.85 * tuck) + lower * 3 * (1 - sealed) * (1 - tuck);
  const lift = (upper * 3.4 + jaw * 2) * (1 - sealed);
  const corner = Y + 1 - smile * 4.2 * (1 - jaw * 0.5) + jaw * 4;
  const top = Y - lift;
  const bottom = Y + open - tuck * 2.5 * (1 - sealed);
  const round = Math.max(0, -wide);
  const thickTop = (5 + round * 1.8) * (1 - 0.5 * sealed);
  const thickBottom = (7.5 + round * 2) * (1 - 0.45 * sealed) * (1 - 0.35 * tuck);
  const l = X - half;
  const r = X + half;
  const c = half * (0.42 - round * 0.24); // rounder shapes need steeper sides
  // A cubic reaches three quarters of the way to its handles
  const reach = (from, to) => from + (to - from) * 4 / 3;
  const it = reach(corner, top);
  const ib = reach(corner, bottom);
  const ob = reach(corner, bottom + thickBottom);
  const bow = top - thickTop;

  const inner = `M${n(l)} ${n(corner)}C${n(l + c)} ${n(it)} ${n(r - c)} ${n(it)} ${n(r)} ${n(corner)}`
    + `C${n(r - c)} ${n(ib)} ${n(l + c)} ${n(ib)} ${n(l)} ${n(corner)}Z`;
  const upperLip = `M${n(l - 3)} ${n(corner)}C${n(l + c * 0.8)} ${n(corner - (corner - bow) * 0.8)} ${n(X - 11)} ${n(bow - 1.5)} ${n(X - 5)} ${n(bow - 0.5)}`
    + `Q${X} ${n(bow + 2.2)} ${n(X + 5)} ${n(bow - 0.5)}`
    + `C${n(X + 11)} ${n(bow - 1.5)} ${n(r - c * 0.8)} ${n(corner - (corner - bow) * 0.8)} ${n(r + 3)} ${n(corner)}`
    + `L${n(r)} ${n(corner)}C${n(r - c)} ${n(it)} ${n(l + c)} ${n(it)} ${n(l)} ${n(corner)}Z`;
  const lowerLip = `M${n(l - 3)} ${n(corner)}C${n(l + c * 0.7)} ${n(ob)} ${n(r - c * 0.7)} ${n(ob)} ${n(r + 3)} ${n(corner)}`
    + `L${n(r)} ${n(corner)}C${n(r - c)} ${n(ib)} ${n(l + c)} ${n(ib)} ${n(l)} ${n(corner)}Z`;

  const teethY = Y - 5.5;
  const teeth = `M${n(X - half * 0.86)} ${n(teethY)}H${n(X + half * 0.86)}V${n(Y + 2.5)}Q${X} ${n(Y + 5.5)} ${n(X - half * 0.86)} ${n(Y + 2.5)}Z`;
  const drop = bottom - 2.5 + jaw;
  const teethLow = `M${n(X - half * 0.62)} ${n(drop + 9)}V${n(drop + 1)}Q${X} ${n(drop - 1.5)} ${n(X + half * 0.62)} ${n(drop + 1)}V${n(drop + 9)}Z`;
  const tip = bottom + 1 - tongue * Math.max(0, bottom - Y - 1) - jaw * 3;
  const tongueShape = `M${n(X - half * 0.6)} ${n(bottom + 12)}C${n(X - half * 0.6)} ${n(tip - 1)} ${n(X + half * 0.6)} ${n(tip - 1)} ${n(X + half * 0.6)} ${n(bottom + 12)}Z`;

  const chin = 243 + jaw * 9 * (1 - sealed * 0.8);
  const cheek = 172 + jaw * 2;
  const face = `M94 128C94 90 226 90 226 128V${n(cheek)}C226 ${n(chin - 32)} 197 ${n(chin)} 160 ${n(chin)}S94 ${n(chin - 32)} 94 ${n(cheek)}Z`;
  const under = bottom + thickBottom + 4;
  const shade = `M${n(X - 13)} ${n(under)}Q${X} ${n(under + 4.5)} ${n(X + 13)} ${n(under)}`;
  const shine = `M${n(X - half * 0.35)} ${n(bottom + thickBottom * 0.45)}Q${X} ${n(bottom + thickBottom * 0.62)} ${n(X + half * 0.35)} ${n(bottom + thickBottom * 0.45)}`;
  return { inner, upperLip, lowerLip, teeth, teethLow, tongue: tongueShape, face, shade, shine, lift };
}

export { REST };
