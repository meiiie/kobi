function windowBuffer(beats, emit) {
  const hop = beats ? 7680 : 7800;
  let samples = new Int16Array(beats ? 32000 : 15600);
  let count = 0;
  return (channel) => {
    if (!channel) {
      if (count) emit(null);
      count = 0;
      return;
    }
    for (const value of channel) {
      const sample = Math.max(-1, Math.min(1, value));
      samples[count++] = Math.round(sample * (sample < 0 ? 32768 : 32767));
      if (count === samples.length) {
        const next = new Int16Array(samples.length);
        next.set(samples.subarray(hop));
        emit(samples.buffer);
        samples = next;
        count = next.length - hop;
      }
    }
  };
}

let workletUnavailable = false;

async function loadWorklet(context, timeoutMs = 500) {
  if (workletUnavailable || !context.audioWorklet) return false;
  let timer;
  try {
    const ok = await Promise.race([
      context.audioWorklet.addModule('/pcm-worklet.mjs').then(() => true),
      new Promise((resolve) => { timer = setTimeout(() => resolve(false), timeoutMs); }),
    ]);
    if (!ok) workletUnavailable = true;
    return ok;
  } catch {
    workletUnavailable = true;
    return false;
  } finally {
    clearTimeout(timer);
  }
}

export class CryAudio {
  constructor(peer, track, callbacks) {
    this.peer = peer;
    this.track = track;
    this.callbacks = callbacks;
    this.context = new AudioContext({ sampleRate: 16_000, sinkId: { type: 'none' } });
  }

  async start() {
    const context = this.context;
    const hasFallback = typeof context.createScriptProcessor === 'function';
    if (context.sampleRate !== 16_000 || (!context.audioWorklet && !hasFallback)) {
      throw new Error('Cần trình duyệt hỗ trợ xử lý âm thanh 16 kHz.');
    }
    const useWorklet = await loadWorklet(context);
    if (!useWorklet && !hasFallback) {
      throw new Error('Không tải được bộ xử lý âm thanh 16 kHz.');
    }
    if (this.closed) return;
    this.input = context.createMediaStreamSource(new MediaStream([this.track]));
    const mute = context.createGain();
    mute.gain.value = 0;
    this.request = new AbortController();
    this.processors = [];
    const connect = (beats, classify, receive, error) => {
      const channel = { classify, receive, error };
      let node;
      if (useWorklet) {
        node = new AudioWorkletNode(context, 'kobi-pcm', {
          channelCount: 1, channelCountMode: 'explicit', processorOptions: { beats },
        });
        node.port.onmessage = ({ data }) => void this.submit(data, channel);
      } else {
        node = context.createScriptProcessor(4096, 1, 1);
        const push = windowBuffer(beats, (data) => void this.submit(data, channel));
        node.onaudioprocess = ({ inputBuffer }) => push(inputBuffer.getChannelData(0));
      }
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
      node.port?.close();
      if ('onaudioprocess' in node) node.onaudioprocess = null;
      node.disconnect();
    }
    this.input?.disconnect();
    void this.context.close().catch(() => {});
  }
}
