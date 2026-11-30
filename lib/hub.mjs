// In-memory local hub state bridging the PC AI viewer and companion watch devices (e.g. iPhone).
const ALLOWED_KINDS = new Set([
  'lost', 'restored', 'motion', 'dim', 'cry', 'crySustained', 'faceLost', 'faceRecovered',
]);
const ALLOWED_SOURCES = new Set(['inFrame', 'multiFace', 'unknown']);
const ALLOWED_FEEDBACK = new Set(['correct', 'incorrect', 'unknown']);
const ALLOWED_ACTIONS = new Set(['toggleAudio', 'togglePose']);

export class HubBridge {
  #seq = 0;
  #state = null;
  #stateAt = 0;
  #events = [];
  #evicted = new Set();
  #commands = [];
  #clock;
  #ttlMs;

  constructor({ clock = () => Date.now(), ttlMs = 30_000 } = {}) {
    this.#clock = clock;
    this.#ttlMs = ttlMs;
  }

  online() {
    return this.#state !== null && this.#clock() - this.#stateAt <= this.#ttlMs;
  }

  publishState(patch) {
    if (!patch || typeof patch !== 'object') return;
    this.#stateAt = this.#clock();
    this.#state = {
      feedState: typeof patch.feedState === 'string' ? patch.feedState.slice(0, 32) : 'idle',
      audioEngine: typeof patch.audioEngine === 'string' ? patch.audioEngine.slice(0, 48) : '',
      faceLabel: typeof patch.faceLabel === 'string' ? patch.faceLabel.slice(0, 80) : '',
      aiAudioOn: Boolean(patch.aiAudioOn),
      aiPoseOn: Boolean(patch.aiPoseOn),
      relayReady: Boolean(patch.relayReady),
      updatedAt: this.#stateAt,
    };
    this.#seq += 1;
  }

  clearHub() {
    this.#state = null;
    this.#stateAt = 0;
    this.#seq += 1;
  }

  publishEvent(entry) {
    if (!entry || typeof entry !== 'object') return null;
    if (typeof entry.id !== 'string' || !entry.id || !ALLOWED_KINDS.has(entry.kind)) return null;
    const row = {
      id: entry.id.slice(0, 64),
      at: Number.isFinite(entry.at) ? entry.at : this.#clock(),
      kind: entry.kind,
      source: ALLOWED_SOURCES.has(entry.source) ? entry.source : null,
      feedback: ALLOWED_FEEDBACK.has(entry.feedback) ? entry.feedback : null,
      seq: ++this.#seq,
    };
    const idx = this.#events.findIndex(e => e.id === row.id);
    if (idx >= 0) this.#events[idx] = row;
    else if (this.#evicted.has(row.id)) return null;
    else this.#events.unshift(row);
    for (const old of this.#events.splice(60)) this.#evicted.add(old.id);
    if (this.#evicted.size > 500) this.#evicted.delete(this.#evicted.values().next().value);
    return row;
  }

  setFeedback(id, feedback) {
    if (typeof id !== 'string' || !id) return false;
    if (feedback !== null && !ALLOWED_FEEDBACK.has(feedback)) return false;
    const row = this.#events.find(e => e.id === id);
    if (row) {
      row.feedback = feedback;
      row.seq = ++this.#seq;
    }
    this.#commands.push({ seq: ++this.#seq, action: 'feedback', id: id.slice(0, 64), feedback });
    if (this.#commands.length > 40) this.#commands.splice(0, this.#commands.length - 40);
    return true;
  }

  enqueueCommand(action) {
    if (!ALLOWED_ACTIONS.has(action)) return false;
    this.#commands.push({ seq: ++this.#seq, action });
    if (this.#commands.length > 40) this.#commands.splice(0, this.#commands.length - 40);
    return true;
  }

  drainCommands(since = 0) {
    const out = this.#commands.filter(c => c.seq > since);
    return { seq: this.#seq, commands: out };
  }

  snapshot() {
    const up = this.online();
    return {
      seq: this.#seq,
      hubOnline: up,
      state: up ? this.#state : null,
      events: this.#events,
    };
  }
}
