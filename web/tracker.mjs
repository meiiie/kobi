const radians = Math.PI / 180;
const angles = ['yaw', 'pitch', 'roll'];

function iou(a, b) {
  const area = box => (box[2] - box[0]) * (box[3] - box[1]);
  const w = Math.max(0, Math.min(a[2], b[2]) - Math.max(a[0], b[0]));
  const h = Math.max(0, Math.min(a[3], b[3]) - Math.max(a[1], b[1]));
  return w * h / (area(a) + area(b) - w * h);
}

export class MultiTracker {
  constructor({ iouMin = 0.2, distMax = 0.25, maxMissMs = 1500, alpha = 0.65 } = {}) {
    Object.assign(this, { iouMin, distMax, maxMissMs, alpha });
    this.reset();
  }

  reset() {
    this.tracks = [];
    this.nextId = 1;
  }

  update(detections, nowMs) {
    this.tracks = this.tracks.filter(track => nowMs - track.lastSeen <= this.maxMissMs);
    const pairs = [];
    detections.forEach(({ box }, index) => {
      for (const track of this.tracks) {
        const last = track.lastBox;
        const overlap = iou(last, box);
        const dist = Math.hypot(last[0] + last[2] - box[0] - box[2], last[1] + last[3] - box[1] - box[3]) / 2;
        if (overlap >= this.iouMin || dist < this.distMax) {
          pairs.push({ index, track, score: overlap + (dist < this.distMax ? 1 - dist / this.distMax : 0) });
        }
      }
    });
    pairs.sort((a, b) => b.score - a.score);
    const matches = new Map();
    const used = new Set();
    for (const { index, track } of pairs) {
      if (matches.has(index) || used.has(track)) continue;
      matches.set(index, track);
      used.add(track);
    }

    const blend = (old, value) => (1 - this.alpha) * old + this.alpha * value;
    return detections.map((detection, index) => {
      let track = matches.get(index);
      if (!track) {
        track = { id: this.nextId++, age: 0, vectors: {} };
        this.tracks.push(track);
      }
      const { box, kappa } = detection;
      track.box = box.map((value, i) => track.age && i < 4 ? blend(track.box[i], value) : value);
      track.lastBox = box;
      track.lastSeen = nowMs;
      const result = { id: track.id, box: track.box, kappa, age: ++track.age };
      for (const key of angles) {
        const angle = detection[key];
        if (Number.isFinite(angle)) {
          const value = [Math.cos(angle * radians), Math.sin(angle * radians)];
          const previous = track.vectors[key];
          const [cos, sin] = track.vectors[key] = previous ? value.map((v, i) => blend(previous[i], v)) : value;
          result[key] = Math.atan2(sin, cos) / radians;
        }
      }
      return result;
    });
  }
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
