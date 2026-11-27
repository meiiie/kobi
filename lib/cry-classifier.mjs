import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { SessionError } from './sessions.mjs';

export const pcmBytes = 31_200;
export const beatsBytes = 64_000;

export const poseBytes = 192 * 192 * 3;
export const faceBytes = 640 * 640 * 3;

function validBoxes(boxes) {
  return Array.isArray(boxes) && boxes.length <= 32 && boxes.every(box =>
    Array.isArray(box) && box.length === 5 && box.every(n => Number.isFinite(n) && n >= 0 && n <= 1) &&
    box[0] < box[2] && box[1] < box[3]);
}

export class ModelWorker {
  #child;
  #current;

  constructor(python, model, { standalone = false, pose = false, beats = false, sslam = false, face = false } = {}) {
    this.python = python;
    this.standalone = standalone;
    this.pose = pose;
    this.beats = beats || sslam;
    this.sslam = sslam;
    this.face = face;
    this.model = model;
  }

  #start() {
    const script = fileURLToPath(new URL('../tools/cry_yamnet.py', import.meta.url));
    const args = [this.model, this.face ? '--face-worker' : this.pose ? '--pose-worker' : this.sslam ? '--sslam-worker' : this.beats ? '--beats-worker' : '--worker'];
    if (!this.standalone) args.unshift(script);
    const child = spawn(this.python, args, {
      windowsHide: true,
      stdio: ['pipe', 'pipe', 'ignore'],
    });
    this.#child = child;
    const lines = createInterface({ input: child.stdout, crlfDelay: Infinity });
    lines.on('line', line => {
      if (this.#child !== child || !this.#current) return;
      try {
        const result = JSON.parse(line);
        const valid = this.face ? validBoxes(result) : this.pose
          ? Array.isArray(result) && result.length === 17 && result.every(point =>
            Array.isArray(point) && point.length === 3 && point.every(Number.isFinite))
          : Number.isFinite(result) && result >= 0 && result <= 1;
        if (!valid) throw new Error();
        this.#finish(null, result);
      } catch { this.close(); }
    });
    const ended = () => { if (this.#child === child) this.close(); };
    child.on('error', ended);
    child.on('exit', ended);
    child.stdin.on('error', ended);
  }

  score(pcm) {
    if (pcm.length !== (this.face ? faceBytes : this.pose ? poseBytes : this.beats ? beatsBytes : pcmBytes)) throw new SessionError(400, 'Kích thước đầu vào không hợp lệ.');
    if (this.#current) throw new SessionError(429, 'Bộ phân tích đang bận.');
    if (!this.#child) this.#start();
    return new Promise((resolve, reject) => {
      const timer = setTimeout(() => this.close(), 5_000);
      this.#current = { resolve, reject, timer };
      this.#child.stdin.write(pcm);
    });
  }

  #finish(error, score) {
    if (!this.#current) return;
    const { resolve, reject, timer } = this.#current;
    clearTimeout(timer);
    this.#current = undefined;
    if (error) reject(error);
    else resolve(score);
  }

  close() {
    this.#child?.kill();
    this.#child = undefined;
    this.#finish(new SessionError(503, 'Bộ phân tích chưa sẵn sàng.'));
  }

  preload() {
    if (!this.#child) this.#start();
  }
}

export { ModelWorker as CryClassifier };
