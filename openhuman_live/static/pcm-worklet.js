// AudioWorkletProcessor: downsamples native mic Float32 (44.1k/48k) to 16kHz PCM16 mono (~40ms frames)

class Pcm16DownsamplerProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetRate = 16000;
    this.ratio = sampleRate / this.targetRate;
    this.phase = 0;
    this.chunkSamples = 640; // 40ms @ 16kHz
    this.outBuffer = new Int16Array(this.chunkSamples);
    this.outIndex = 0;
    this.rmsAccum = 0;
    this.rmsCount = 0;
    this.muted = false;

    this.port.onmessage = (event) => {
      if (event.data && typeof event.data.muted === "boolean") {
        this.muted = event.data.muted;
      }
    };
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input[0] || input[0].length === 0) {
      return true;
    }
    const channel = input[0];
    const len = channel.length;

    while (this.phase < len) {
      const idx = Math.floor(this.phase);
      const frac = this.phase - idx;
      const s0 = channel[idx];
      const s1 = idx + 1 < len ? channel[idx + 1] : s0;
      const sample = this.muted ? 0 : s0 + (s1 - s0) * frac;
      const clamped = Math.max(-1, Math.min(1, sample));

      this.outBuffer[this.outIndex++] = clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff;
      this.rmsAccum += clamped * clamped;
      this.rmsCount += 1;

      if (this.outIndex >= this.chunkSamples) {
        const rms = Math.sqrt(this.rmsAccum / Math.max(1, this.rmsCount));
        const copy = new Int16Array(this.outBuffer);
        this.port.postMessage({ pcm: copy.buffer, rms }, [copy.buffer]);
        this.outIndex = 0;
        this.rmsAccum = 0;
        this.rmsCount = 0;
      }

      this.phase += this.ratio;
    }

    this.phase -= len;
    return true;
  }
}

registerProcessor("pcm16-downsampler", Pcm16DownsamplerProcessor);
