// Lowers the microphone to 16 kHz mono and posts 512-sample frames of 16-bit PCM.
class PcmSender extends AudioWorkletProcessor {
  constructor() {
    super();
    this.step = sampleRate / 16000; // input samples per output sample
    this.sum = 0;
    this.count = 0;
    this.left = this.step;
    this.frame = new Int16Array(512);
    this.filled = 0;
  }

  process([input]) {
    const samples = input[0];
    if (!samples) return true;
    for (const sample of samples) {
      this.sum += sample;
      this.count++;
      this.left--;
      if (this.left > 0) continue;
      this.left += this.step;
      const value = Math.max(-1, Math.min(1, this.sum / this.count));
      this.sum = this.count = 0;
      this.frame[this.filled++] = value * 32767;
      if (this.filled === 512) {
        this.port.postMessage(this.frame.buffer, [this.frame.buffer]);
        this.frame = new Int16Array(512);
        this.filled = 0;
      }
    }
    return true;
  }
}
registerProcessor("pcm-sender", PcmSender);
