import { describeHeadDirection, linkBodyTracks, MultiTracker, pickHeadAtPoint, projectHeadAxes } from './tracker.mjs';

const size = 192;
const fullFrame = { x: 0, y: 0, w: 1, h: 1 };
const links = [[5, 6], [5, 7], [7, 9], [6, 8], [8, 10], [5, 11], [6, 12],
  [11, 12], [11, 13], [13, 15], [12, 14], [14, 16]];
const outerJoints = new Set([9, 10, 13, 14, 15, 16]);
const trackColors = ['#38bdf8', '#fbbf24', '#34d399', '#a78bfa'];

export function validRoi(value) {
  if (!value || typeof value !== 'object') return null;
  const { x, y, w, h } = value;
  const minSize = 0.05;
  if (![x, y, w, h].every(Number.isFinite) || x < 0 || y < 0 || x >= 1 || y >= 1 ||
      w < minSize || h < minSize || x + w > 1.001 || y + h > 1.001) return null;

  const left = Math.min(x, 1 - minSize), top = Math.min(y, 1 - minSize);
  return { x: left, y: top, w: Math.min(w, 1 - left), h: Math.min(h, 1 - top) };
}

// Transform the model's square input back into the original video coordinates.
export function visibleJoints(points, width, height) {
  const scale = size / Math.max(width, height);
  const w = width * scale, h = height * scale;
  const joints = points.map(([y, x, score], index) => {
    const px = (x * size - (size - w) / 2) / w;
    const py = (y * size - (size - h) / 2) / h;
    const threshold = outerJoints.has(index) ? 0.45 : 0.35;
    return score >= threshold && px >= 0 && px <= 1 && py >= 0 && py <= 1 ? [px, py] : null;
  });
  const torso = [5, 6, 11, 12].filter(i => joints[i]).length;
  return torso >= 3 && joints.filter(Boolean).length >= 5 ? joints : [];
}

function unletterbox([x, y, u, v], width, height) {
  const edge = Math.max(width, height);
  const dx = (edge - width) / 2, dy = (edge - height) / 2;
  const clip = n => Math.min(1, Math.max(0, n));
  return [
    clip((x * edge - dx) / width), clip((y * edge - dy) / height),
    clip((u * edge - dx) / width), clip((v * edge - dy) / height),
  ];
}

const inPicture = ([x, y, u, v]) => x < u && y < v;

export function visibleFaces(boxes, width, height) {
  return boxes.map(box => unletterbox(box, width, height)).filter(inPicture);
}

function visibleDetections(detections, width, height) {
  return detections.map(({ box, ...rest }) => {
    if (rest.face) {
      const face = unletterbox(rest.face, width, height);
      rest.face = inPicture(face) ? [...face, rest.face[4]] : null;
    }
    return { ...rest, box: [...unletterbox(box, width, height), box[4]] };
  }).filter(({ box }) => inPicture(box));
}

function torsoCenter(joints) {
  const points = [5, 6, 11, 12].map(i => joints[i]).filter(Boolean);
  return points.length >= 3 ? [0, 1].map(axis => points.reduce((sum, xy) => sum + xy[axis], 0) / points.length) : null;
}

function inputCanvas(edge) {
  const canvas = document.createElement('canvas');
  canvas.width = canvas.height = edge;
  return { ctx: canvas.getContext('2d', { willReadFrequently: true }), rgb: new Uint8Array(edge * edge * 3) };
}

function drawVideoCrop(ctx, video, crop) {
  const edge = ctx.canvas.width;
  const sw = video.videoWidth * crop.w, sh = video.videoHeight * crop.h;
  const scale = edge / Math.max(sw, sh);
  const w = sw * scale, h = sh * scale;
  ctx.fillStyle = 'black';
  ctx.fillRect(0, 0, edge, edge);
  ctx.drawImage(video, video.videoWidth * crop.x, video.videoHeight * crop.y, sw, sh,
    (edge - w) / 2, (edge - h) / 2, w, h);
}

function readRgb({ ctx, rgb }) {
  const edge = ctx.canvas.width;
  const rgba = ctx.getImageData(0, 0, edge, edge).data;
  for (let i = 0, j = 0; i < rgba.length; i += 4) {
    rgb[j++] = rgba[i]; rgb[j++] = rgba[i + 1]; rgb[j++] = rgba[i + 2];
  }
  return rgb;
}

async function request(scorer, kind, rgb, signal) {
  const started = performance.now();
  const value = await scorer.request(kind, rgb, signal);
  return value == null ? null : { value, ms: Math.round(performance.now() - started) };
}

async function inferPose(scorer, input, signal) {
  return request(scorer, 'pose', readRgb(input), signal);
}

const percentage = score => Math.round(score * 100) + '%';
const signedAngle = angle => (Math.round(angle) > 0 ? '+' : '') + Math.round(angle) + '°';

function placeLabelRect(x, y, w, h, canvasW, canvasH, placed) {
  if (w > canvasW || h > canvasH) return null;
  const left = Math.max(0, Math.min(x, canvasW - w));
  const top = Math.max(0, Math.min(y, canvasH - h));
  const blockers = placed.filter(rect => left < rect.x + rect.w && left + w > rect.x);
  const candidates = [top, ...blockers.flatMap(rect => [rect.y - h, rect.y + rect.h])];
  candidates.sort((a, b) => Math.abs(a - top) - Math.abs(b - top));
  const free = candidates.find(y => y >= 0 && y + h <= canvasH &&
    blockers.every(rect => y + h <= rect.y || y >= rect.y + rect.h));
  return free === undefined ? null : { x: left, y: free, w, h };
}

function drawAxes(ctx, { box, yaw, pitch, roll }, width, height) {
  const [x, y, u, v] = box;
  const cx = (x + u) * width / 2, cy = (y + v) * height / 2;
  const size = Math.min(44, Math.max(12, Math.min((u - x) * width, (v - y) * height) * .65));
  const axes = projectHeadAxes(yaw, pitch, roll);
  for (const [axis, color] of [['x', '#f87171'], ['y', '#4ade80'], ['z', '#60a5fa']]) {
    const [dx, dy] = axes[axis];
    const ex = cx + dx * size, ey = cy + dy * size;
    ctx.strokeStyle = ctx.fillStyle = color;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(ex, ey);
    ctx.stroke();
    if (axis !== 'z') continue;
    ctx.beginPath();
    const length = Math.hypot(dx, dy) * size;
    if (length < 3) ctx.arc(ex, ey, 2.5, 0, 2 * Math.PI);
    else {
      const angle = Math.atan2(dy, dx);
      const tip = Math.min(7, length);
      ctx.moveTo(ex, ey);
      ctx.lineTo(ex - tip * Math.cos(angle - .55), ey - tip * Math.sin(angle - .55));
      ctx.lineTo(ex - tip * Math.cos(angle + .55), ey - tip * Math.sin(angle + .55));
    }
    ctx.fill();
  }
}

export class VideoPose {
  constructor(overlay, onError, onFaceChange, useFaceDetector, scorer, onObservation = null,
    { useHeadPose = false, usePose = true, onTelemetry = null } = {}) {
    this.scorer = scorer;
    this.overlay = overlay;
    this.onError = onError;
    this.onFaceChange = onFaceChange;
    this.onObservation = onObservation;
    this.onTelemetry = onTelemetry;
    this.useFaceDetector = useFaceDetector;
    this.useHeadPose = useHeadPose;
    this.usePose = usePose;
    this.face = new FaceVisibility();
    this.headTracker = new MultiTracker({ initScore: 0.42, trackScore: 0.22, minHits: 2, maxMissMs: 8000, coastMs: 1200 });
    this.bodyTracker = new MultiTracker({ initScore: 0.34, trackScore: 0.20, minHits: 2, maxMissMs: 8000, coastMs: 1200 });
    this.pinnedHeadId = null;
    this.epoch = 0;
    this.ctx = inputCanvas(size);
    this.faceCtx = useFaceDetector ? inputCanvas(640) : null;
    this.controller = new AbortController();
  }

  setInspect(enabled) {
    if (this.inspect === enabled) return;
    this.inspect = enabled;
    if (enabled && this.useHeadPose) this.faceCtx ??= inputCanvas(640);
    if (enabled) return;
    this.resetInspection();
    this.onTelemetry?.(null);
    if (this.lastFrame && this.fresh(this.lastFrame)) this.draw(this.lastFrame);
    else this.overlay.hidden = true;
  }

  fresh({ video, seconds, epoch }, maxDelay = .5) {
    const delay = video.currentTime - seconds;
    return epoch === this.epoch && !this.controller.signal.aborted && !document.hidden && !video.paused && delay >= 0 && delay < maxDelay;
  }

  currentHeadFrame(video) {
    const age = video.currentTime - this.headFrame?.seconds;
    return age >= 0 && age < 1.5 ? this.headFrame : null;
  }

  togglePinAt(nx, ny, crop = fullFrame) {
    const frame = this.lastFrame;
    if (!this.inspect || !frame || !this.fresh(frame)) return false;
    const heads = this.currentHeadFrame(frame.video)?.heads ?? [];
    const hit = pickHeadAtPoint(heads, (nx - crop.x) / crop.w, (ny - crop.y) / crop.h);
    if (hit == null && this.pinnedHeadId == null) return false;
    this.pinnedHeadId = hit === this.pinnedHeadId ? null : hit;
    this.draw(frame);
    return true;
  }

  async analyzeFaces(frame, signal) {
    const runHead = this.inspect && this.useHeadPose && !this.headRequest;
    if (!this.useFaceDetector && !runHead) return null;
    if (!this.useFaceDetector) drawVideoCrop(this.faceCtx.ctx, frame.video, frame.crop);
    const rgb = readRgb(this.faceCtx);
    const face = this.useFaceDetector ? request(this.scorer, 'face', rgb, signal) : null;
    if (runHead) void this.analyzeHeads(frame, rgb, signal);
    return face;
  }

  async analyzeHeads(frame, rgb, signal) {
    const pending = this.headRequest = new AbortController();
    let result;
    try {
      result = await request(this.scorer, 'head', rgb, AbortSignal.any([pending.signal, signal]));
    } catch { /* Inspection can continue while the head worker is unavailable. */ }
    if (this.headRequest !== pending) return;
    this.headRequest = null;
    if (!this.fresh(frame, 1.5)) return;
    if (result?.value.head) {
      const { bodies, heads } = result.value.head;
      const { width, height, crop, seconds } = frame;
      const visible = detections => visibleDetections(detections, width * crop.w, height * crop.h);
      this.headFrame = {
        seconds, ms: result.ms,
        bodies: this.bodyTracker.update(visible(bodies.map(box => ({ box }))), seconds * 1000),
        heads: this.headTracker.update(visible(heads), seconds * 1000),
      };
    } else this.headFrame = null;
    if (this.lastFrame && this.fresh(this.lastFrame)) this.draw(this.lastFrame);
  }

  async sample(video, crop = fullFrame) {
    if (this.lastDrawnAt != null && video.currentTime - this.lastDrawnAt >= .5) {
      this.overlay.hidden = true;
      this.label = '';
      if (this.inspect) this.onTelemetry?.(null);
    }
    if (this.busy || this.controller.signal.aborted) return;
    this.busy = true;
    const epoch = this.epoch;
    const { videoWidth: width, videoHeight: height, currentTime } = video;
    const frame = { video, crop, width, height, seconds: currentTime, epoch };
    try {
      const signal = AbortSignal.any([this.controller.signal, AbortSignal.timeout(8000)]);
      if (this.useFaceDetector) {
        drawVideoCrop(this.faceCtx.ctx, video, crop);
        if (this.usePose) this.ctx.ctx.drawImage(this.faceCtx.ctx.canvas, 0, 0, size, size);
      } else if (this.usePose) drawVideoCrop(this.ctx.ctx, video, crop);
      const [body, face] = await Promise.allSettled([
        this.usePose ? inferPose(this.scorer, this.ctx, signal) : null,
        this.analyzeFaces(frame, signal),
      ]);
      if (this.controller.signal.aborted || epoch !== this.epoch || document.hidden || video.paused) return;
      const delay = video.currentTime - currentTime;
      if (delay < 0 || delay >= 0.5) { this.reset(); return; }
      if (body.status === 'rejected' && (!this.useFaceDetector || face.status === 'rejected')) throw new Error();
      const faceResult = face.value?.value;
      const bodyResult = body.value?.value;
      const boxes = faceResult ? visibleFaces(faceResult.boxes, width * crop.w, height * crop.h) : null;
      const multipleFaces = boxes?.length > 1;
      const detectedJoints = bodyResult && (!multipleFaces || this.inspect)
        ? visibleJoints(bodyResult.points, width * crop.w, height * crop.h) : [];
      const joints = multipleFaces ? [] : detectedJoints;
      const missing = this.useFaceDetector ? boxes?.length === 0 : bodyResult && !(joints[0] && (joints[1] || joints[2]));
      if (missing) this.unclearSince ??= currentTime;
      else this.unclearSince = null;
      this.label = '';
      if (this.useFaceDetector && !boxes) this.label = 'Đang chờ bộ nhận diện mặt';
      else if (boxes?.length > 1) this.label = 'Có nhiều khuôn mặt';
      else if (this.unclearSince != null && currentTime - this.unclearSince >= 1) {
        if (!this.useFaceDetector) this.label = 'Chưa theo dõi được mũi và mắt';
        else if (width >= 1280 && crop.w >= 0.99 && crop.h >= 0.99) this.label = 'Chưa thấy mặt · Bấm Chọn vùng quanh bé';
        else this.label = 'Chưa tìm thấy khuôn mặt';
      }
      if (this.useFaceDetector && (!boxes || boxes.length > 1)) this.face.reset();
      else if (this.face.sample(joints, currentTime)) this.onFaceChange('faceLost', currentTime);
      else if (this.face.recovered) this.onFaceChange('faceRecovered', currentTime);
      if (this.onObservation) {
        this.onObservation({
          faces: boxes ? boxes.length : null,
          torso: torsoCenter(joints),
          faceVisible: Boolean((boxes && boxes.length === 1) || (joints[0] && (joints[1] || joints[2]))),
          seconds: currentTime,
        });
      }
      this.lastFrame = { ...frame, joints, boxes, detectedJoints, faceBoxes: faceResult?.boxes,
        poseMs: body.value?.ms ?? null, faceMs: face.value?.ms ?? null };
      this.draw(this.lastFrame);
    } catch {
      if (!this.controller.signal.aborted) this.onError();
    } finally { this.busy = false; }
  }

  draw(frame) {
    const { video, width, height, crop, seconds, boxes } = frame;
    const joints = this.inspect ? frame.detectedJoints : frame.joints;
    const canvas = this.overlay;
    canvas.width = 640;
    canvas.height = Math.max(1, Math.round(640 * height / width));
    const ctx = canvas.getContext('2d');
    const drawWidth = canvas.width * crop.w, drawHeight = canvas.height * crop.h;
    ctx.translate(canvas.width * crop.x, canvas.height * crop.y);
    ctx.strokeStyle = '#49bdff'; ctx.fillStyle = 'white'; ctx.lineWidth = 2;
    for (const [a, b] of links) {
      if (!joints[a] || !joints[b]) continue;
      ctx.beginPath();
      ctx.moveTo(joints[a][0] * drawWidth, joints[a][1] * drawHeight);
      ctx.lineTo(joints[b][0] * drawWidth, joints[b][1] * drawHeight);
      ctx.stroke();
    }
    for (const joint of joints.filter(Boolean)) {
      ctx.beginPath();
      ctx.arc(joint[0] * drawWidth, joint[1] * drawHeight, 3, 0, 2 * Math.PI);
      ctx.fill();
    }
    if (this.inspect) {
      const head = this.currentHeadFrame(video);
      canvas.hidden = !this.drawInspection(ctx, frame, head, drawWidth, drawHeight);
    } else if (boxes?.length === 1) {
      const [x, y, u, v] = boxes[0];
      ctx.strokeStyle = '#44acff';
      ctx.strokeRect(x * drawWidth, y * drawHeight, (u-x) * drawWidth, (v-y) * drawHeight);
      canvas.hidden = false;
    } else canvas.hidden = !joints.length;
    this.lastDrawnAt = seconds;
  }

  drawInspection(ctx, frame, head, width, height) {
    const { faceBoxes, detectedJoints, poseMs, faceMs } = frame;
    const faces = faceBoxes ? visibleDetections(faceBoxes.map(box => ({ box })), frame.width * frame.crop.w, frame.height * frame.crop.h) : [];
    const heads = [...(head?.heads ?? [])].sort((a, b) => a.id - b.id);
    const bodies = linkBodyTracks(heads, head?.bodies ?? []);
    const pinnedTrack = heads.find(({ id }) => id === this.pinnedHeadId);
    const kappaYaw = pinnedTrack?.kappa?.[0];
    const pinnedDirection = pinnedTrack && !pinnedTrack.coasting && Number.isFinite(kappaYaw)
      ? describeHeadDirection(pinnedTrack.yaw, kappaYaw) : '';
    const trackOpacity = (headId, coasting) => {
      if (pinnedTrack) return headId === pinnedTrack.id ? 1 : .35;
      return coasting ? .65 : 1;
    };
    const color = id => trackColors[(id - 1) % trackColors.length];
    const { width: canvasW, height: canvasH } = ctx.canvas;
    const offsetX = canvasW * frame.crop.x, offsetY = canvasH * frame.crop.y;
    const placed = [];
    const drawBox = ([x, y, u, v], text, color, opacity = 1, lineWidth = 2) => {
      ctx.globalAlpha = opacity;
      ctx.lineWidth = lineWidth;
      ctx.strokeStyle = color;
      ctx.strokeRect(x * width, y * height, (u - x) * width, (v - y) * height);
      const rect = placeLabelRect(offsetX + x * width, offsetY + y * height - 16,
        ctx.measureText(text).width + 8, 16, canvasW, canvasH, placed);
      if (rect) placed.push({ ...rect, text, color, opacity });
    };
    ctx.font = '600 11px ui-monospace, monospace';
    for (const track of heads) {
      const { id, box, yaw, pitch, roll, coasting } = track;
      const pinned = track === pinnedTrack;
      drawBox(box, `${pinned ? '★ ' : ''}#${id} Đầu ${percentage(box[4])} Y${signedAngle(yaw)} P${signedAngle(pitch)} R${signedAngle(roll)}`,
        color(id), trackOpacity(id, coasting), pinned ? 2.5 : 2);
      drawAxes(ctx, track, width, height);
    }
    for (const { headId, personId, box, coasting } of bodies) {
      const pinned = headId != null && headId === this.pinnedHeadId;
      drawBox(box, `${pinned ? '★ ' : ''}#${personId} Thân ${percentage(box[4])}`,
        color(personId), trackOpacity(headId, coasting), pinned ? 2.5 : 2);
    }
    for (const { box } of faces) drawBox(box, `Mặt ${percentage(box[4])}`, '#7dd3fc');
    let derotatedFaces = 0;
    for (const { id, face, coasting } of heads) {
      if (!face || coasting) continue;
      drawBox(face, `Mặt xoay ${percentage(face[4])}`, '#34d399', trackOpacity(id, coasting));
      derotatedFaces++;
    }
    ctx.globalAlpha = 1;
    const torso = torsoCenter(detectedJoints);
    if (torso) {
      ctx.beginPath();
      ctx.arc(torso[0] * width, torso[1] * height, 4, 0, 2 * Math.PI);
      ctx.fillStyle = 'white';
      ctx.fill();
    }
    for (const { x, y, w, h, text, color, opacity } of placed) {
      ctx.globalAlpha = opacity;
      ctx.fillStyle = '#0b1220e6';
      ctx.fillRect(x - offsetX, y - offsetY, w, h);
      ctx.fillStyle = color;
      ctx.fillText(text, x - offsetX + 4, y - offsetY + 12);
    }
    ctx.globalAlpha = 1;
    this.onTelemetry?.({
      faceCount: faceBoxes ? faces.length : null, faceMs,
      poseJoints: poseMs == null ? null : detectedJoints.filter(Boolean).length, poseMs,
      bodyTracks: bodies.length, headTracks: heads.length, headMs: head?.ms ?? null, heads,
      pinnedHeadId: this.pinnedHeadId, pinnedDirection, derotatedFaces,
    });
    return faces.length || bodies.length || heads.length || detectedJoints.length;
  }

  resetInspection() {
    this.headRequest?.abort();
    this.headRequest = this.headFrame = null;
    this.pinnedHeadId = null;
    this.bodyTracker.reset();
    this.headTracker.reset();
    if (this.inspect) this.onTelemetry?.(null);
  }

  close() {
    this.controller.abort();
    this.reset();
  }

  reset() {
    this.epoch++;
    this.unclearSince = null;
    this.label = '';
    this.lastDrawnAt = null;
    this.lastFrame = null;
    this.resetInspection();
    this.face.reset();
    this.overlay.hidden = true;
  }
}

// Records loss of nose/eye landmarks on a previously visible, continuous torso track.
export class FaceVisibility {
  constructor() { this.reset(); }

  reset() {
    this.previous = null;
    this.visibleSince = null;
    this.missingSince = null;
    this.armed = false;
    this.awaitingReturn = false;
    this.recovered = false;
  }

  sample(joints, seconds) {
    this.recovered = false;
    const torso = [5, 6, 11, 12].map(i => joints[i]).filter(Boolean);
    if (torso.length < 3 || !Number.isFinite(seconds)) {
      this.reset();
      return false;
    }
    const center = [0, 1].map(axis => torso.reduce((v, xy) => v + xy[axis], 0) / torso.length);
    const previous = this.previous;
    if (previous && (seconds <= previous.seconds || seconds - previous.seconds > 0.8 ||
        Math.hypot(center[0] - previous.center[0], center[1] - previous.center[1]) > 0.15)) this.reset();
    this.previous = { center, seconds };
    if (joints[0] && (joints[1] || joints[2])) {
      this.missingSince = null;
      this.visibleSince ??= seconds;
      if (seconds - this.visibleSince >= 1) {
        this.armed = true;
        this.recovered = this.awaitingReturn;
        this.awaitingReturn = false;
      }
    } else {
      this.visibleSince = null;
      if (!this.armed || joints[0] || joints[1] || joints[2]) {
        this.missingSince = null;
        return false;
      }
      this.missingSince ??= seconds;
      if (seconds - this.missingSince >= 2) {
        this.armed = false;
        this.awaitingReturn = true;
        return true;
      }
    }
    return false;
  }
}
