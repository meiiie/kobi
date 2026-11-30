export class LiveMonitor {
  constructor({ staleMs = 3_000 } = {}) {
    this.staleMs = staleMs;
    this.reset();
  }

  reset() {
    this.epoch = null;
    this.lastFrame = null;
    this.hadVideo = false;
    this.outage = false;
  }

  replace(epoch) {
    if (this.epoch === epoch) return;
    this.epoch = epoch;
    this.lastFrame = null;
  }

  frame(epoch, now) {
    if (epoch === null || epoch !== this.epoch) return false;
    this.lastFrame = now;
    this.hadVideo = true;
    return true;
  }

  read(now, { waiting = false, interrupted = false } = {}) {
    if (interrupted) this.lastFrame = null;
    if (!interrupted && this.lastFrame !== null && now - this.lastFrame < this.staleMs) {
      const restored = this.outage;
      this.outage = false;
      return { state: 'live', restored, lost: false };
    }
    const unavailable = interrupted || this.lastFrame !== null || (this.hadVideo && !this.epoch);
    const lost = this.hadVideo && !this.outage && (this.lastFrame === null || unavailable);
    if (lost) this.outage = true;
    const state = unavailable ? 'unavailable' : this.hadVideo ? 'reconnecting' : waiting ? 'waiting' : 'connecting';
    return { state, restored: false, lost };
  }
}

export class MotionDetector {
  reset() {
    this.previous = null;
    this.previousMean = 0;
    this.active = false;
    this.high = 0;
    this.low = 0;
    this.ratio = 0;
  }

  constructor() { this.reset(); }

  sample(luma) {
    let brightness = 0;
    let minimum = 255;
    let maximum = 0;
    for (let i = 0; i < luma.length; i += 1) {
      const value = luma[i];
      brightness += value;
      minimum = Math.min(minimum, value);
      maximum = Math.max(maximum, value);
    }
    const mean = brightness / luma.length;
    const clear = luma.length > 0 && mean >= 22 && maximum - minimum >= 16;
    if (!clear) {
      this.reset();
      return { clear, began: false };
    }
    let changed = 0;
    let maxTileRatio = 0;
    if (this.previous) {
      const shift = mean - this.previousMean;
      const width = 48;
      const tileWidth = 12;
      const tileHeight = 9;
      const tiles = luma.length === width * 27 ? new Uint8Array(4 * 3) : null;
      for (let i = 0; i < luma.length; i += 1) {
        if (Math.abs((luma[i] - this.previous[i]) - shift) >= 25) {
          changed += 1;
          if (tiles) {
            const tileRow = Math.floor(i / (width * tileHeight));
            const tileColumn = Math.floor((i % width) / tileWidth);
            tiles[tileRow * 4 + tileColumn] += 1;
          }
        }
      }
      if (tiles) maxTileRatio = Math.max(...tiles) / (tileWidth * tileHeight);
    }
    this.ratio = changed / luma.length;
    const motion = this.ratio >= 0.12 || maxTileRatio >= 0.28;
    this.previous = luma;
    this.previousMean = mean;
    this.high = motion ? Math.min(this.high + 1, 2) : 0;
    this.low = motion ? 0 : Math.min(this.low + 1, 5);
    if (this.low >= 5) this.active = false;
    const began = this.high >= 2 && !this.active;
    if (began) this.active = true;
    return { clear, began };
  }
}

export class CryEpisodes {
  constructor({ enter = 0.10, exit = 0.04, attack = 1, release = 8 } = {}) {
    this.enter = enter;
    this.exit = exit;
    this.attack = attack;
    this.release = release;
    this.reset();
  }

  reset() {
    this.high = 0;
    this.low = 0;
    this.active = false;
  }

  sample(score) {
    if (!Number.isFinite(score) || score < 0 || score > 1) {
      this.reset();
      return false;
    }
    this.high = score >= this.enter ? Math.min(this.high + 1, this.attack) : 0;
    this.low = score <= this.exit ? Math.min(this.low + 1, this.release) : 0;
    if (this.low >= this.release) this.active = false;
    const began = this.high >= this.attack && !this.active;
    if (began) this.active = true;
    return began;
  }
}

export class SustainedCry {
  constructor({ enter = 0.24, exit = 0.12 } = {}) {
    this.enter = enter;
    this.exit = exit;
    this.reset();
  }
  reset() { this.recent = []; this.active = false; this.quiet = 0; this.lastScoreAt = null; }
  sample(score, now = performance.now()) {
    // Eight hops span the same observation period as the quiet release below.
    if (this.lastScoreAt !== null && now - this.lastScoreAt >= 8 * 480) this.reset();
    if (!Number.isFinite(score) || score < 0 || score > 1) {
      this.recent.length = 0;
      this.quiet = 0;
      return false;
    }
    this.lastScoreAt = now;
    this.recent.push(score >= this.enter);
    if (this.recent.length > 3) this.recent.shift();
    this.quiet = score < this.exit ? this.quiet + 1 : 0;
    if (this.quiet >= 8) this.active = false;
    if (this.active || this.recent.filter(Boolean).length < 2) return false;
    this.active = true;
    return true;
  }
}

// Attributes an already-detected audio cry to the tracked subject in frame without ever suppressing audio alerts.
export class CrySourceAttribution {
  constructor({ windowMs = 2_500, staleMs = 1_500, gapMs = 900, motionThreshold = 0.03, torsoThreshold = 0.015 } = {}) {
    this.windowMs = windowMs;
    this.staleMs = staleMs;
    this.gapMs = gapMs;
    this.motionThreshold = motionThreshold;
    this.torsoThreshold = torsoThreshold;
    this.reset();
  }

  reset() {
    this.samples = [];
    this.lastAt = null;
    this.lastTorso = null;
  }

  observe({ now, clear = false, faces = null, torso = null, faceVisible = false, motionRatio = 0 } = {}) {
    if (!Number.isFinite(now)) return;
    if (this.lastAt !== null && (now < this.lastAt || now - this.lastAt > this.gapMs)) this.reset();
    if (!clear) {
      this.reset();
      return;
    }
    let torsoMove = 0;
    if (torso && this.lastTorso) {
      const dist = Math.hypot(torso[0] - this.lastTorso[0], torso[1] - this.lastTorso[1]);
      if (dist > 0.15) {
        // Sudden jump suggests a different subject or camera cut; do not merge pre-jump evidence.
        this.reset();
      } else {
        torsoMove = dist;
      }
    }
    this.lastAt = now;
    this.lastTorso = torso ? [torso[0], torso[1]] : null;
    const subject = faces === 1 || (faces !== null && faces === 0 && Boolean(torso)) || (faces === null && Boolean(torso));
    const multiFace = typeof faces === 'number' && faces > 1;
    const active = (Number.isFinite(motionRatio) && motionRatio >= this.motionThreshold) || torsoMove >= this.torsoThreshold;
    this.samples.push({ now, subject, multiFace, faceVisible: Boolean(faceVisible), active });
    const cutoff = now - this.windowMs;
    while (this.samples.length && this.samples[0].now < cutoff) this.samples.shift();
  }

  attribute(now) {
    if (!Number.isFinite(now) || this.lastAt === null || now - this.lastAt > this.staleMs) return 'unknown';
    const cutoff = now - this.windowMs;
    const recent = this.samples.filter(s => s.now >= cutoff);
    if (recent.length < 2) return 'unknown';
    if (recent.some(s => s.multiFace)) return 'multiFace';
    const subjectHits = recent.filter(s => s.subject).length;
    if (subjectHits < 2 || subjectHits * 2 < recent.length) return 'unknown';
    const hasActivity = recent.some(s => s.active) || recent.some(s => s.faceVisible);
    return hasActivity ? 'inFrame' : 'unknown';
  }
}
