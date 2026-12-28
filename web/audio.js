// Microphone capture and speech playback. Nothing here is recorded or kept.
import { follow } from "./avatar.js";

let context = null;
let speaker = null; // analyser that every sound passes through
let playing = new Set();
let cues = []; // mouth shapes on the audio clock, in ms
let endsAt = 0; // context time at which the last queued sound finishes
let generation = 0; // goes up whenever playback is stopped
let mic = null; // { stream, nodes }

// Call from a tap: browsers keep audio locked until then.
export function unlock() {
  if (!window.AudioContext) return;
  if (!context) {
    context = new AudioContext({ latencyHint: "interactive" });
    speaker = context.createAnalyser();
    speaker.fftSize = 1024;
    // Less boom and more clarity, for small speakers above all
    const low = new BiquadFilterNode(context, { type: "lowshelf", frequency: 220, gain: -4 });
    const high = new BiquadFilterNode(context, { type: "highshelf", frequency: 2500, gain: 5 });
    speaker.connect(low).connect(high).connect(context.destination);
  }
  context.resume();
}

export const canPlay = () => context?.state === "running";
export const micOn = () => mic !== null;

// ---------- playback ----------

// A small audio file from the project page
export const decode = (bytes) => context.decodeAudioData(bytes);

export function play(samples, rate, mouth) {
  const buffer = context.createBuffer(1, samples.length, rate);
  const channel = buffer.getChannelData(0);
  for (let i = 0; i < samples.length; i++) channel[i] = samples[i] / 32768;
  queue(buffer, mouth);
}

// Queues one sentence with its mouth cues.
export function queue(buffer, mouth) {
  const source = context.createBufferSource();
  source.buffer = buffer;
  source.connect(speaker);
  const at = Math.max(context.currentTime + 0.02, endsAt);
  source.start(at);
  endsAt = at + buffer.duration + 0.22; // a breath between sentences
  playing.add(source);
  source.onended = () => playing.delete(source);
  cues = cues.concat(mouth.map(([ms, shape, stress]) => [at * 1000 + ms, shape, stress]));
  follow(cues, heardAt, loudness);
}

// currentTime runs ahead of the ear by the output delay (large on Bluetooth speakers)
const outputDelay = () => context.outputLatency || context.baseLatency || 0;
const heardAt = () => (context.currentTime - outputDelay()) * 1000;

export function stopPlayback() {
  generation++;
  for (const source of playing) source.stop();
  playing.clear();
  cues = [];
  endsAt = 0;
}

// Resolves true once everything queued has been heard, or false if it was stopped.
export async function playedOut() {
  const mine = generation;
  while (mine === generation && context.currentTime < endsAt) {
    await new Promise((done) => setTimeout(done, 50));
  }
  return mine === generation;
}

// How far the jaw opens for the sound playing now: about 1 for normal speech
const wave = new Float32Array(1024);
function loudness() {
  speaker.getFloatTimeDomainData(wave);
  let energy = 0;
  for (const value of wave) energy += value * value;
  return Math.min(1.15, 0.65 + 2.5 * Math.sqrt(energy / wave.length));
}

// ---------- microphone ----------

export async function openMic({ onFrame, onLost, wanted }) {
  if (!navigator.mediaDevices?.getUserMedia || !context?.audioWorklet) {
    throw new DOMException("No microphone support", "NotSupportedError");
  }
  const stream = await navigator.mediaDevices.getUserMedia({
    audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
  });
  await context.audioWorklet.addModule("audio-worklet.js");
  if (!wanted()) { // the visitor left while the browser was asking
    for (const track of stream.getTracks()) track.stop();
    return false;
  }
  closeMic();
  const source = context.createMediaStreamSource(stream);
  // Remove what 16 kHz audio cannot hold before the worklet lowers the rate.
  const filter = new BiquadFilterNode(context, { type: "lowpass", frequency: 7200, Q: 0.7 });
  const sender = new AudioWorkletNode(context, "pcm-sender", { numberOfOutputs: 0 });
  sender.port.onmessage = ({ data }) => onFrame(data);
  source.connect(filter).connect(sender);
  stream.getAudioTracks()[0].onended = () => {
    closeMic();
    onLost();
  };
  mic = { stream, nodes: [source, filter, sender] };
  return true;
}

export function closeMic() {
  if (!mic) return;
  for (const track of mic.stream.getTracks()) {
    track.onended = null;
    track.stop();
  }
  for (const node of mic.nodes) node.disconnect();
  mic = null;
}
