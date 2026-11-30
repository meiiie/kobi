const MAX_BOX_BYTES = 16 * 1024 * 1024;

export class Mp4BoxFramer {
  #header = new Uint8Array(16);
  #headerSize = 0;
  #box;
  #boxSize = 0;
  #ftyp;
  #moof;

  *push(chunk) {
    for (let offset = 0; offset < chunk.length;) {
      if (!this.#box) {
        const end = Math.min(chunk.length, offset + (this.#headerSize < 8 ? 8 : 16) - this.#headerSize);
        this.#header.set(chunk.subarray(offset, end), this.#headerSize);
        this.#headerSize += end - offset;
        offset = end;
        if (this.#headerSize < 8) continue;
        const header = new DataView(this.#header.buffer);
        const size32 = header.getUint32(0);
        if (size32 === 1 && this.#headerSize < 16) continue;
        const size = size32 === 1 ? Number(header.getBigUint64(8)) : size32;
        if (size < this.#headerSize || size > MAX_BOX_BYTES) throw new Error('Invalid MP4 box size');
        this.#box = new Uint8Array(size);
        this.#box.set(this.#header.subarray(0, this.#headerSize));
        this.#boxSize = this.#headerSize;
        this.#headerSize = 0;
      }
      const end = Math.min(chunk.length, offset + this.#box.length - this.#boxSize);
      this.#box.set(chunk.subarray(offset, end), this.#boxSize);
      this.#boxSize += end - offset;
      offset = end;
      if (this.#boxSize !== this.#box.length) continue;

      const box = this.#box;
      this.#box = undefined;
      const type = String.fromCharCode(...box.subarray(4, 8));
      if (type === 'ftyp') this.#ftyp = box;
      if (type === 'moof') this.#moof = box;
      const first = type === 'moov' ? this.#ftyp : type === 'mdat' ? this.#moof : undefined;
      if (!first) continue;
      if (type === 'moov') this.#ftyp = undefined;
      else this.#moof = undefined;
      const segment = new Uint8Array(first.length + box.length);
      segment.set(first);
      segment.set(box, first.length);
      yield segment;
    }
  }
}

export function computeLiveEdgeAction({
  currentTime, bufferedEnd, bufferedStart, lag = bufferedEnd - currentTime, currentRate = 1,
}) {
  if (currentTime < bufferedStart - 0.05) {
    const length = bufferedEnd - bufferedStart;
    return { seekTo: bufferedStart + Math.min(0.05, length / 2), playbackRate: 1 };
  }
  if (lag > 2.4) return { seekTo: Math.max(bufferedStart, bufferedEnd - 0.35), playbackRate: 1 };
  if (lag > 1.45 || (currentRate >= 1.10 && lag > 0.95)) return { seekTo: null, playbackRate: 1.10 };
  if (lag > 0.85 || (currentRate > 1 && lag > 0.45)) return { seekTo: null, playbackRate: 1.05 };
  return { seekTo: null, playbackRate: 1 };
}

function mediaOperation(target, event, signal, run) {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted();
    const finish = error => {
      target.removeEventListener(event, complete);
      target.removeEventListener('error', fail);
      target.removeEventListener('sourceclose', fail);
      signal.removeEventListener('abort', abort);
      if (error) reject(error);
      else resolve();
    };
    const complete = () => finish();
    const fail = () => finish(new Error('RTSP media operation failed'));
    const abort = () => finish(signal.reason);
    target.addEventListener(event, complete);
    target.addEventListener('error', fail);
    target.addEventListener('sourceclose', fail);
    signal.addEventListener('abort', abort);
    try { run(); } catch (error) { finish(error); }
  });
}

export class RtspMsePlayer {
  #video;
  #url;
  #mime;
  #controller = new AbortController();
  #objectUrl;
  #timer;

  constructor(video, url, mime) {
    this.#video = video;
    this.#url = url;
    this.#mime = mime;
  }

  async start() {
    const video = this.#video;
    const { signal } = this.#controller;
    signal.throwIfAborted();
    const MediaSource = window.MediaSource;
    if (!MediaSource?.isTypeSupported?.(this.#mime)) {
      if (this.#mime?.includes('hvc1.')) throw new DOMException('Unsupported RTSP HEVC profile', 'NotSupportedError');
      video.src = this.#url;
      return;
    }

    const source = new MediaSource();
    this.#objectUrl = URL.createObjectURL(source);
    await mediaOperation(source, 'sourceopen', signal, () => { video.src = this.#objectUrl; });
    const sb = source.addSourceBuffer(this.#mime);
    const update = run => mediaOperation(sb, 'updateend', signal, run);
    const response = await fetch(this.#url, { signal });
    if (!response.ok || !response.body) throw new Error('RTSP stream unavailable');
    const reader = response.body.getReader();
    const framer = new Mp4BoxFramer();
    this.#timer = setInterval(() => this.#followLiveEdge(), 250);
    try {
      while (true) {
        const { value, done } = await reader.read();
        if (done) throw new Error('RTSP stream ended');
        for (const segment of framer.push(value)) {
          try {
            await update(() => sb.appendBuffer(segment));
          } catch (error) {
            if (error.name !== 'QuotaExceededError' || !sb.buffered.length) throw error;
            const start = sb.buffered.start(0);
            const cutoff = video.currentTime - 0.5;
            if (cutoff <= start) throw error;
            await update(() => sb.remove(start, cutoff));
            await update(() => sb.appendBuffer(segment));
          }
          this.#followLiveEdge();
          if (!sb.updating && sb.buffered.length && sb.buffered.start(0) < video.currentTime - 12) {
            await update(() => sb.remove(sb.buffered.start(0), video.currentTime - 8));
          }
        }
      }
    } finally {
      clearInterval(this.#timer);
      this.#controller.abort();
      reader.releaseLock();
    }
  }

  #followLiveEdge() {
    const video = this.#video;
    const { buffered, currentTime } = video;
    if (!buffered.length || video.seeking) return;
    const bufferedEnd = buffered.end(buffered.length - 1);
    let range = 0;
    while (range + 1 < buffered.length && currentTime >= buffered.end(range) - 0.02) range++;
    const bufferedStart = buffered.start(range);
    const lag = bufferedEnd - currentTime;
    const inGap = currentTime < bufferedStart - 0.05;
    const { seekTo, playbackRate } = computeLiveEdgeAction({
      currentTime, bufferedStart, bufferedEnd: inGap ? buffered.end(range) : bufferedEnd, lag,
      currentRate: video.playbackRate,
    });
    if (seekTo !== null) {
      video.currentTime = inGap ? seekTo : Math.max(buffered.start(buffered.length - 1), seekTo);
    }
    if (video.playbackRate !== playbackRate) video.playbackRate = playbackRate;
  }

  stop() {
    this.#controller.abort();
    clearInterval(this.#timer);
    this.#video.pause();
    this.#video.removeAttribute('src');
    this.#video.load();
    this.#video.playbackRate = 1;
    if (this.#objectUrl) URL.revokeObjectURL(this.#objectUrl);
    this.#objectUrl = undefined;
  }
}
