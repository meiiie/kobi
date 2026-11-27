class PCMWindow extends AudioWorkletProcessor {
  constructor(options) {
    super();
    this.hop = options.processorOptions?.beats ? 7680 : 7800;
    this.samples = new Int16Array(options.processorOptions?.beats ? 32000 : 15600);
    this.count = 0;
  }

  process(inputs) {
    const channel = inputs[0]?.[0];
    if (!channel) {
      if (this.count) this.port.postMessage(null);
      this.count = 0;
      return true;
    }
    for (const value of channel) {
      const sample = Math.max(-1, Math.min(1, value));
      this.samples[this.count++] = Math.round(sample * (sample < 0 ? 32768 : 32767));
      if (this.count === this.samples.length) {
        const next = new Int16Array(this.samples.length);
        next.set(this.samples.subarray(this.hop));
        this.port.postMessage(this.samples.buffer, [this.samples.buffer]);
        this.samples = next;
        this.count = next.length - this.hop;
      }
    }
    return true;
  }
}

registerProcessor('kobi-pcm', PCMWindow);
