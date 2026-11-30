const radians = Math.PI / 180;
const angles = ['yaw', 'pitch', 'roll'];
const area = ([x, y, u, v]) => (u - x) * (v - y);

export function describeHeadDirection(yawDeg, kappaYaw = null) {
  if (!Number.isFinite(yawDeg) || (Number.isFinite(kappaYaw) && kappaYaw < 2)) return '';
  const yaw = ((yawDeg + 180) % 360 + 360) % 360 - 180;
  if (Math.abs(yaw) <= 45) return 'Hướng mặt về camera';
  if (Math.abs(yaw) <= 125) return yaw > 0 ? 'Quay mặt sang trái' : 'Quay mặt sang phải';
  return 'Quay mặt khỏi camera';
}

export function pickHeadAtPoint(heads, px, py, pad = .04) {
  if (!(px >= 0 && px <= 1 && py >= 0 && py <= 1)) return null;
  let id = null, smallest = Infinity;
  for (const head of heads) {
    const [x, y, u, v] = head.box;
    if (px < x - pad || px > u + pad || py < y - pad || py > v + pad) continue;
    const size = area(head.box);
    if (size < smallest) {
      id = head.id;
      smallest = size;
    }
  }
  return id;
}

function iou(a, b) {
  const w = Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0]));
  const h = Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
  return w * h / (area(a) + area(b) - w * h);
}

export class MultiTracker {
  constructor({
    initScore = 0.42, trackScore = 0.22, minHits = 2, maxMissMs = 8000,
    coastMs = 1200, iouMin = 0.15, distMax = 0.28, alpha = 0.65,
  } = {}) {
    Object.assign(this, { initScore, trackScore, minHits, maxMissMs, coastMs, iouMin, distMax, alpha });
    this.reset();
  }

  reset() {
    this.tracks = [];
    this.nextId = 1;
  }

  update(detections, nowMs) {
    this.tracks = this.tracks.filter(track => nowMs - track.lastSeen <= (track.id ? this.maxMissMs : 1200));
    const confirmed = this.tracks.filter(track => track.id);
    const tentative = this.tracks.filter(track => !track.id);
    const high = [], low = [];
    detections.forEach(({ box }, index) => {
      if (box[4] >= this.initScore) high.push(index);
      else if (box[4] >= this.trackScore) low.push(index);
    });

    const matches = new Map();
    const used = new Set();
    const associate = (indices, tracks) => {
      const pairs = [];
      for (const index of indices) {
        if (matches.has(index)) continue;
        const { box } = detections[index];
        for (const track of tracks) {
          if (used.has(track)) continue;
          const last = track.lastBox;
          const overlap = iou(last, box);
          const dist = Math.hypot(last[0] + last[2] - box[0] - box[2], last[1] + last[3] - box[1] - box[3]) / 2;
          if (overlap >= this.iouMin || dist < this.distMax) {
            pairs.push({ index, track, score: overlap + (dist < this.distMax ? 1 - dist / this.distMax : 0) });
          }
        }
      }
      pairs.sort((a, b) => b.score - a.score);
      for (const { index, track } of pairs) {
        if (matches.has(index) || used.has(track)) continue;
        matches.set(index, track);
        used.add(track);
      }
    };

    associate(high, confirmed);
    associate(low, confirmed);
    associate(high, tentative);

    for (const [index, track] of matches) this.#observe(track, detections[index], nowMs);
    for (const index of high) {
      if (matches.has(index)) continue;
      const track = { hits: 0, vectors: {} };
      this.#observe(track, detections[index], nowMs);
      this.tracks.push(track);
      matches.set(index, track);
    }

    const visible = detections.flatMap((_, index) => {
      const track = matches.get(index);
      return track?.id ? [track.result] : [];
    });
    for (const track of confirmed) {
      if (!used.has(track) && nowMs - track.lastSeen <= this.coastMs) {
        visible.push({ ...track.result, coasting: true });
      }
    }
    return visible;
  }

  #observe(track, { box, kappa, ...detection }, nowMs) {
    const blend = (old, value) => (1 - this.alpha) * old + this.alpha * value;
    const previousBox = track.result?.box;
    const smoothed = box.map((value, i) => previousBox && i < 4 ? blend(previousBox[i], value) : value);
    track.lastBox = box;
    track.lastSeen = nowMs;
    track.hits++;
    if (!track.id && (track.hits >= this.minHits || box[4] >= .75)) track.id = this.nextId++;
    const result = { id: track.id, box: smoothed, yaw: undefined, pitch: undefined, roll: undefined,
      kappa, age: track.hits, coasting: false };
    if (detection.face !== undefined) result.face = detection.face;
    for (const key of angles) {
      const angle = detection[key];
      if (Number.isFinite(angle)) {
        const value = [Math.cos(angle * radians), Math.sin(angle * radians)];
        const previous = track.vectors[key];
        const [cos, sin] = track.vectors[key] = previous ? value.map((v, i) => blend(previous[i], v)) : value;
        result[key] = Math.atan2(sin, cos) / radians;
      }
    }
    track.result = result;
  }
}

export function linkBodyTracks(heads, bodies) {
  const padding = .08;
  const pairs = [];
  for (const { id, box: [x, y, u, v] } of heads) {
    const cx = (x + u) / 2, cy = (y + v) / 2;
    for (const body of bodies) {
      const [left, top, right, bottom] = body.box;
      if (cx < left - padding || cx > right + padding || cy < top - padding || cy > bottom + padding) continue;
      const distance = Math.hypot(cx - (left + right) / 2, cy - (top + bottom) / 2);
      pairs.push({ id, body, size: area(body.box), distance });
    }
  }
  pairs.sort((a, b) => a.size - b.size || a.distance - b.distance);
  const linked = new Map(), used = new Set();
  for (const { id, body } of pairs) {
    if (linked.has(body) || used.has(id)) continue;
    linked.set(body, id);
    used.add(id);
  }
  return bodies.map(body => {
    const headId = linked.get(body) ?? null;
    return { ...body, personId: headId ?? body.id, headId };
  });
}

export function projectHeadAxes(yawDeg, pitchDeg, rollDeg) {
  const yaw = yawDeg * radians, pitch = pitchDeg * radians, roll = rollDeg * radians;
  const cy = Math.cos(yaw), sy = Math.sin(yaw);
  const cp = Math.cos(pitch), sp = Math.sin(pitch);
  const cr = Math.cos(roll), sr = Math.sin(roll);
  const screen = (x, y) => [cr * x + sr * y, -sr * x + cr * y];
  // PINTO applies pitch, yaw, then image roll. Nose points along negative camera depth.
  return { x: screen(cy, 0), y: screen(-sy * sp, cp), z: screen(-sy * cp, -sp) };
}
