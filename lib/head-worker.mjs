import { spawn } from 'node:child_process';
import { createInterface } from 'node:readline';
import { fileURLToPath } from 'node:url';
import { faceBytes } from './cry-classifier.mjs';
import { SessionError } from './sessions.mjs';

const script = fileURLToPath(new URL('../tools/head_pose_worker.py', import.meta.url));
const validBox = box => Array.isArray(box) && box.length === 5 &&
  box.every(value => Number.isFinite(value) && value >= 0 && value <= 1) && box[0] < box[2] && box[1] < box[3];
const validBoxes = boxes => Array.isArray(boxes) && boxes.length <= 8 && boxes.every(validBox);
const validAngle = value => Number.isFinite(value) && Math.abs(value) <= 180;
const validHead = head => head && validBox(head.box) && [head.yaw, head.pitch, head.roll].every(validAngle) &&
  Array.isArray(head.kappa) && head.kappa.length === 3 && head.kappa.every(Number.isFinite) &&
  (head.face == null || validBox(head.face));

export class HeadPoseWorker {
  #child;
  #current;

  constructor(python, yoloModel, hfhpeModel, { yunetModel = null } = {}) {
    this.python = python;
    this.models = [yoloModel, hfhpeModel];
    if (yunetModel) this.models.push('--yunet', yunetModel);
  }

  #start() {
    const child = spawn(this.python, [script, ...this.models], { windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'] });
    this.#child = child;
    const ended = () => { if (this.#child === child) this.close(); };
    child.on('error', ended);
    child.on('exit', ended);
    child.stdin.on('error', ended);
    createInterface({ input: child.stdout, crlfDelay: Infinity }).on('line', line => {
      if (this.#child !== child || !this.#current) return;
      try {
        const result = JSON.parse(line);
        if (!validBoxes(result.bodies) || !validBoxes(result.faces) || !Array.isArray(result.heads) ||
            result.heads.length > 6 || !result.heads.every(validHead) || !Number.isFinite(result.ms) || result.ms < 0) {
          throw new Error();
        }
        clearTimeout(this.#current.timer);
        this.#current.resolve(result);
        this.#current = undefined;
      } catch { this.close(); }
    });
  }

  score(rgb640) {
    if (rgb640.length !== faceBytes) throw new SessionError(400, 'Kích thước đầu vào không hợp lệ.');
    if (this.#current) throw new SessionError(429, 'Bộ phân tích đang bận.');
    if (!this.#child) this.#start();
    return new Promise((resolve, reject) => {
      this.#current = { resolve, reject, timer: setTimeout(() => this.close(), 8_000) };
      this.#child.stdin.write(rgb640);
    });
  }

  close() {
    const child = this.#child;
    this.#child = undefined;
    child?.kill();
    if (!this.#current) return;
    clearTimeout(this.#current.timer);
    this.#current.reject(new SessionError(503, 'Bộ phân tích hướng đầu chưa sẵn sàng.'));
    this.#current = undefined;
  }
}
