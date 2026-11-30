const interval = 650;
const deadline = 5_000;

class APIError extends Error {
  constructor(status, message) {
    super(message);
    this.status = status;
  }
}

function waitForICE(peer) {
  if (peer.iceGatheringState === 'complete') return Promise.resolve();
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => finish(new Error('Hết thời gian thu thập địa chỉ WebRTC.')), deadline);
    function finish(error) {
      clearTimeout(timer);
      peer.removeEventListener('icegatheringstatechange', onChange);
      error ? reject(error) : resolve();
    }
    function onChange() {
      if (peer.iceGatheringState === 'complete') finish();
    }
    peer.addEventListener('icegatheringstatechange', onChange);
  });
}

export class LocalPeer {
  constructor(role, key, handlers = {}) {
    this.role = role;
    this.key = key;
    this.handlers = handlers;
    this.prefix = handlers.prefix ?? '/api/';
    this.client = crypto.randomUUID();
  }

  async api(path, body, keepalive = false) {
    const headers = { 'X-Monitor-Role': this.role, 'X-Monitor-Client': this.client };
    if (this.key) headers.Authorization = `Bearer ${this.key}`;
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    const response = await fetch(`${this.prefix}${path}`, {
      method: body === undefined ? 'GET' : 'POST',
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      cache: 'no-store',
      signal: AbortSignal.timeout(deadline),
      keepalive,
      redirect: 'error',
    });
    if (response.status === 204) return null;
    const data = await response.json();
    if (!response.ok) throw new APIError(response.status, data.error);
    return data;
  }

  async start(stream) {
    this.running = true;
    this.stream = stream;
    try {
      const state = await this.api('join', {});
      if (!this.running) {
        await this.api('leave', {});
        return;
      }
      this.joined = true;
      this.nextState = state;
      void this.poll();
    } catch (error) {
      this.running = false;
      throw error;
    }
  }

  async request(kind, input, signal) {
    const call = this.call;
    if (!this.running || this.role !== 'watch' || !call) return null;
    let response;
    try {
      response = await fetch('/api/' + kind, {
        method: 'POST',
        headers: {
          'X-Monitor-Role': this.role, 'X-Monitor-Client': this.client, 'X-Monitor-Call': call,
          ...(this.key && { Authorization: `Bearer ${this.key}` }), 'Content-Type': 'application/octet-stream',
        },
        body: input,
        redirect: 'error',
        signal: AbortSignal.any([signal, AbortSignal.timeout(7_000)]),
      });
    } catch (error) {
      if (signal.aborted || error.name === 'TimeoutError' || error instanceof TypeError) return null;
      throw error;
    }
    if (this.call !== call || [409, 429, 503].includes(response.status) || (kind === 'head' && response.status === 404)) return null;
    if (!response.ok) throw new Error('Bộ phân tích chưa sẵn sàng.');
    const data = await response.json();
    return this.call === call ? data : null;
  }

  async score(pcm, signal) { return (await this.request('cry', pcm, signal))?.score ?? null; }
  async confirm(pcm, signal) { return (await this.request('beats', pcm, signal))?.score ?? null; }

  async poll() {
    if (!this.running) return;
    try {
      const state = this.nextState ?? await (this.joined ? this.api('state') : this.api('join', {}));
      this.nextState = null;
      if (!this.running) return;
      this.joined = true;
      this.handlers.onNetwork?.(true);
      await this.accept(state);
    } catch (error) {
      if (!this.running) return;
      if (error.status === 401) {
        this.handlers.onUnauthorized?.();
        this.handlers.onError?.(error.message);
        await this.stop();
        return;
      }
      if (error.status === 409) {
        this.joined = false;
        this.replace(null);
      }
      this.handlers.onNetwork?.(false);
      this.handlers.onError?.(error.status ? error.message : 'Mất kết nối máy chủ. Đang thử lại.');
    }
    if (this.running) this.timer = setTimeout(() => void this.poll(), interval);
  }

  replace(call) {
    this.pc?.close();
    this.pc = null;
    this.call = call;
    this.offered = false;
    this.remoteSet = false;
    this.failedAt = null;
    this.handlers.onCall?.(call);
  }

  async accept({ call, description }) {
    if (this.call !== call) this.replace(call);
    if (!call) return;
    if (!this.pc) {
      const peer = new RTCPeerConnection({ iceServers: [], bundlePolicy: 'max-bundle' });
      this.pc = peer;
      peer.ontrack = ({ track }) => {
        if (this.pc === peer) this.handlers.onTrack?.(call, track);
      };
      peer.onconnectionstatechange = () => {
        if (this.pc !== peer) return;
        this.handlers.onConnection?.(peer.connectionState);
        this.failedAt = ['disconnected', 'failed'].includes(peer.connectionState) ? performance.now() : null;
      };
      for (const track of this.stream?.getTracks() ?? []) peer.addTrack(track, this.stream);
    }
    const peer = this.pc;
    if (this.failedAt !== null && performance.now() - this.failedAt > 5_000) {
      await this.api('restart', { call });
      return;
    }
    try {
      if (this.role === 'source' && !this.offered) {
        await peer.setLocalDescription(await peer.createOffer());
        await waitForICE(peer);
        if (this.running && this.pc === peer) await this.api('signal', { call, description: peer.localDescription.toJSON() });
        this.offered = true;
      }
      if (this.running && this.pc === peer && description && !this.remoteSet) {
        await peer.setRemoteDescription(description);
        this.remoteSet = true;
        if (this.role === 'watch') {
          await peer.setLocalDescription(await peer.createAnswer());
          await waitForICE(peer);
          if (this.running && this.pc === peer) await this.api('signal', { call, description: peer.localDescription.toJSON() });
        }
      }
    } catch (error) {
      if (!this.running || this.pc !== peer) return;
      await this.api('restart', { call });
      throw error;
    }
  }

  async stop() {
    clearTimeout(this.timer);
    this.running = false;
    this.replace(null);
    if (this.joined) await this.api('leave', {}, true).catch(() => {});
    this.joined = false;
  }
}
