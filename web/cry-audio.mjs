export class CryAudio {
  constructor(peer, track, callbacks) {
    this.peer = peer;
    this.track = track;
    this.callbacks = callbacks;
    this.context = new AudioContext({ sampleRate: 16_000, sinkId: { type: 'none' } });
  }

  async start() {
    const context = this.context;
    if (context.sampleRate !== 16_000 || !context.audioWorklet) {
      throw new Error('Cần trình duyệt hỗ trợ xử lý âm thanh 16 kHz.');
    }
    await context.audioWorklet.addModule('/pcm-worklet.mjs');
    if (this.closed) return;
    this.input = context.createMediaStreamSource(new MediaStream([this.track]));
    const mute = context.createGain();
    mute.gain.value = 0;
    this.request = new AbortController();
    this.processors = [];
    const connect = (beats, classify, receive, error) => {
      const node = new AudioWorkletNode(context, 'kobi-pcm', {
        channelCount: 1, channelCountMode: 'explicit', processorOptions: { beats },
      });
      const channel = { classify, receive, error };
      node.port.onmessage = ({ data }) => void this.submit(data, channel);
      this.input.connect(node);
      node.connect(mute);
      this.processors.push(node);
    };
    connect(false, (x, s) => this.peer.score(x, s), this.callbacks.score, this.callbacks.error);
    if (this.callbacks.confirm) {
      connect(true, (x, s) => this.peer.confirm(x, s), this.callbacks.confirm, this.callbacks.confirmError);
    }
    mute.connect(context.destination);
    await context.resume();
  }

  async submit(data, channel) {
    if (this.closed || channel.failed) return;
    if (data === null || channel.inFlight) {
      channel.gap = true;
      return;
    }
    if (channel.gap) {
      channel.receive(NaN);
      channel.gap = false;
    }
    channel.inFlight = true;
    try {
      const score = await channel.classify(data, this.request.signal);
      if (!this.closed) channel.receive(score ?? NaN);
    } catch (error) {
      if (!this.closed) {
        channel.failed = true;
        channel.error(error);
      }
    } finally {
      channel.inFlight = false;
    }
  }

  close() {
    this.closed = true;
    this.request?.abort();
    for (const node of this.processors ?? []) {
      node.port.close();
      node.disconnect();
    }
    this.input?.disconnect();
    void this.context.close().catch(() => {});
  }
}
