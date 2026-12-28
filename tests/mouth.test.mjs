// Lip sync checks. Run with: node tests/mouth.test.mjs
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

const source = await readFile(new URL("../web/mouth.js", import.meta.url), "utf8");
const { poseAt, draw, cuesFromText, SHAPES } = await import(`data:text/javascript,${encodeURIComponent(source)}`);
const LEAD = 30;
const at = (cues, t) => poseAt(cues, t - LEAD).pose;
const [JAW, WIDE, PRESS, TUCK] = [0, 1, 4, 5];

// Sounds at the speed Piper really speaks: "baby", "papa", "five", "shoe"
const word = (...shapes) => {
  let t = 100;
  const cues = [[0, "sil", 0]];
  const middle = {};
  for (const [name, length] of shapes) {
    cues.push([t, name, 0]);
    middle[cues.length - 2] = t + length / 2;
    t += length;
  }
  cues.push([t, "sil", 0]);
  return { cues, middle };
};

for (const vowel of ["AA", "EH", "EE", "OH", "OO"]) {
  const { cues, middle } = word(["PP", 40], [vowel, 80], ["PP", 40], [vowel, 80]);
  for (const i of [0, 2]) assert.ok(at(cues, middle[i])[PRESS] * 1.35 >= 0.97, `lips must close for p before ${vowel}`);
  for (const i of [1, 3]) {
    assert.ok(at(cues, middle[i])[JAW] > SHAPES[vowel].at[JAW] * 0.65, `${vowel} must open between closures`);
    assert.ok(at(cues, middle[i])[PRESS] < 0.12, `${vowel} must not be pressed shut`);
  }
}
const five = word(["FF", 60], ["AA", 70], ["EE", 50], ["FF", 40]);
assert.ok(at(five.cues, five.middle[0])[TUCK] > 0.7);
assert.ok(at(five.cues, five.middle[1])[TUCK] < 0.2);

// Rounding is anticipated: the "sh" of "shoe" is rounder than the "sh" of "she"
const shoe = word(["CH", 80], ["OO", 110]);
const she = word(["CH", 80], ["EE", 110]);
assert.ok(at(shoe.cues, shoe.middle[0])[WIDE] < at(she.cues, she.middle[0])[WIDE] - 0.1);

// The mouth never jumps: a full opening takes at least one 60 Hz frame
const line = cuesFromText("Papa may have five blue shoes. नमस्ते, आप कौन हैं?");
for (let t = 0; t < line.at(-1)[0]; t += 4) {
  const [a, b] = [poseAt(line, t).pose, poseAt(line, t + 4).pose];
  a.forEach((value, i) => assert.ok(Math.abs(value - b[i]) < 0.25, `jump at ${t} ms in part ${i}`));
}

for (const { at: pose } of Object.values(SHAPES)) {
  for (const path of Object.values(draw(pose, 1))) assert.ok(!String(path).includes("NaN"));
}
console.log("lip sync ok");
