"""End-to-end verification of KoBi audio-visual cry source attribution on all 41 real videos
plus cross-room negative controls (crying audio paired with flower-silent.mp4)."""
import argparse
import csv
import json
from pathlib import Path
import subprocess
import sys

import av
import numpy as np
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'tools'))
from face_yunet import YuNet


def load_luma_48x27(im):
    arr = np.asarray(im.resize((48, 27), Image.Resampling.BILINEAR).convert('RGB'), dtype=np.int32)
    luma = ((arr[:, :, 0] * 54 + arr[:, :, 1] * 183 + arr[:, :, 2] * 19) >> 8).astype(np.uint8)
    return luma.reshape(-1)


def letterbox_rgb(im, edge):
    padded = ImageOps.pad(im.convert('RGB'), (edge, edge), method=Image.Resampling.BILINEAR, color=(0, 0, 0))
    return np.asarray(padded, dtype=np.uint8)


def decode_audio_16k_pcm16(path):
    resampler = av.AudioResampler(format='s16', layout='mono', rate=16000)
    chunks = []
    with av.open(str(path)) as container:
        if not container.streams.audio:
            return np.zeros(0, dtype=np.int16)
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):
            chunks.append(out.to_ndarray().reshape(-1))
    return np.concatenate(chunks).astype(np.int16) if chunks else np.zeros(0, dtype=np.int16)


def decode_frames_every(path, step_s=0.25):
    frames = []
    with av.open(str(path)) as container:
        origin = None
        next_t = 0.0
        for frame in container.decode(video=0):
            if origin is None:
                origin = frame.time or 0.0
            t = (frame.time or 0.0) - origin
            if t >= next_t:
                frames.append((t, frame.to_image().convert('RGB')))
                next_t = t + step_s
    return frames


def visible_torso_and_face(points, width, height):
    size = 192
    scale = size / max(width, height)
    w, h = width * scale, height * scale
    joints = []
    for y, x, score in points:
        px = (x * size - (size - w) / 2) / w
        py = (y * size - (size - h) / 2) / h
        joints.append([float(px), float(py)] if score >= 0.35 and 0 <= px <= 1 and 0 <= py <= 1 else None)
    torso_pts = [joints[i] for i in (5, 6, 11, 12) if joints[i] is not None]
    if len(torso_pts) < 3 or sum(1 for j in joints if j is not None) < 5:
        return None, False
    center = [sum(p[0] for p in torso_pts) / len(torso_pts), sum(p[1] for p in torso_pts) / len(torso_pts)]
    face_vis = bool(joints[0] is not None and (joints[1] is not None or joints[2] is not None))
    return center, face_vis


class PersistentBeats:
    def __init__(self, beats_exe, beats_xml):
        self.proc = subprocess.Popen(
            [str(beats_exe), str(beats_xml), '--beats-worker'],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )

    def score_pcm(self, pcm16):
        win, hop = 32000, 7680
        if len(pcm16) < win:
            return []
        scores = []
        for start in range(0, len(pcm16) - win + 1, hop):
            chunk = pcm16[start:start + win].tobytes()
            self.proc.stdin.write(chunk)
            self.proc.stdin.flush()
            line = self.proc.stdout.readline().decode('ascii').strip()
            if not line:
                raise RuntimeError('kobi-beats worker closed unexpectedly')
            scores.append(((start + win) / 16000.0, float(line)))
        return scores

    def close(self):
        try:
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()


def run_js_attribution(node_exe, payload):
    js = r"""
import { CrySourceAttribution, MotionDetector, SustainedCry } from './web/monitor.mjs';
const chunks = [];
for await (const c of process.stdin) chunks.push(c);
const data = JSON.parse(Buffer.concat(chunks).toString('utf8'));
const results = [];
for (const item of data) {
  const motion = new MotionDetector();
  const sustained = new SustainedCry();
  const attr = new CrySourceAttribution();
  const timeline = [];
  for (const v of item.visual) timeline.push({ t: v.t * 1000, kind: 'v', v });
  for (const b of item.beats) timeline.push({ t: b[0] * 1000, kind: 'b', score: b[1] });
  timeline.sort((a, b) => a.t - b.t);
  let alerts = [];
  let clear = false;
  for (const ev of timeline) {
    if (ev.kind === 'v') {
      const m = motion.sample(Uint8Array.from(ev.v.luma));
      clear = m.clear;
      attr.observe({
        now: ev.t,
        clear,
        faces: ev.v.faces,
        torso: ev.v.torso,
        faceVisible: ev.v.faceVisible,
        motionRatio: motion.ratio,
      });
    } else {
      if (sustained.sample(ev.score, ev.t)) {
        alerts.push({ t_s: +(ev.t / 1000).toFixed(2), score: +ev.score.toFixed(4), source: attr.attribute(ev.t) });
      }
    }
  }
  results.push({ id: item.id, group: item.group, alerts });
}
process.stdout.write(JSON.stringify(results));
"""
    out = subprocess.check_output(
        [str(node_exe), '--input-type=module', '-e', js],
        input=json.dumps(payload).encode('utf-8'),
        cwd=str(ROOT),
    )
    return json.loads(out.decode('utf-8'))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()

    pkg = ROOT / '.local/KoBi-Tracking-v6/KoBi-Video/runtime'
    node_exe = pkg / 'node.exe'
    beats_exe = pkg / 'analysis/_internal/openvino/libs/kobi-beats.exe'
    beats_xml = pkg / 'analysis/beats-crying-2s.xml'
    yunet = YuNet(pkg / 'analysis/yunet.onnx')

    from ai_edge_litert.interpreter import Interpreter
    movenet = Interpreter(model_path=str(pkg / 'analysis/movenet.tflite'), num_threads=2)
    movenet.allocate_tensors()
    mn_in = movenet.get_input_details()[0]['index']
    mn_out = movenet.get_output_details()[0]['index']

    def extract_visual(video_path):
        vis = []
        for t, im in decode_frames_every(video_path, step_s=0.25):
            luma = load_luma_48x27(im).tolist()
            faces = len(yunet.boxes(letterbox_rgb(im, 320)))
            movenet.set_tensor(mn_in, letterbox_rgb(im, 192)[None])
            movenet.invoke()
            pts = movenet.get_tensor(mn_out).reshape(17, 3)
            torso, face_vis = visible_torso_and_face(pts, im.width, im.height)
            vis.append({'t': round(t, 3), 'luma': luma, 'faces': faces, 'torso': torso, 'faceVisible': bool(faces == 1 or face_vis)})
        return vis

    # Collect all 41 real videos from docs/real-video-results.csv
    manifest_csv = ROOT / 'docs/real-video-results.csv'
    video_dirs = [ROOT / '.local/ave-replay/clips', ROOT / '.local/plos-replay/clips', ROOT / '.local/commons-replay/clips']
    sha_map = {}
    file_map = {}
    import hashlib
    for vd in video_dirs:
        if vd.is_dir():
            for f in sorted(vd.iterdir()):
                if f.is_file():
                    sha_map[hashlib.sha256(f.read_bytes()).hexdigest()] = f
                    file_map.setdefault(f.stem, []).append(f)
                    file_map.setdefault(f.name, []).append(f)

    flower_path = ROOT / '.local/media-check/flower-silent.mp4'
    flower_visual = extract_visual(flower_path)

    payload = []
    beats_worker = PersistentBeats(beats_exe, beats_xml)
    try:
        with manifest_csv.open(encoding='utf-8-sig', newline='') as f:
            rows = list(csv.DictReader(f))
        for idx, row in enumerate(rows, 1):
            vid = row['video_id']
            corpus = row['corpus']
            label = row['source_label']
            is_cry = ('cry' in label.lower()) or ('khóc' in label.lower())
            group = f'{corpus}:{"cry" if is_cry else "other"}'
            expected_sha = row.get('media_sha256')
            path = sha_map.get(expected_sha) if expected_sha else None
            if path is None:
                cands = file_map.get(vid) or file_map.get(Path(vid).stem) or []
                if expected_sha:
                    raise ValueError(f'Missing or SHA-256 mismatch for {vid} ({expected_sha})')
                if not cands:
                    continue
                path = cands[0]
            pcm = decode_audio_16k_pcm16(path)
            beats = beats_worker.score_pcm(pcm)
            vis = extract_visual(path)
            payload.append({'id': vid, 'group': group, 'label': label, 'visual': vis, 'beats': beats})
            if is_cry:
                max_t = beats[-1][0] if beats else 10.0
                fl_sub = [v for v in flower_visual if v['t'] <= max_t + 0.5]
                payload.append({'id': vid + '+flower', 'group': 'cross_room_control', 'label': label + ' (no baby)', 'visual': fl_sub, 'beats': beats})
            if idx % 10 == 0 or idx == len(rows):
                print(f'  Processed {idx}/{len(rows)} videos...', flush=True)
    finally:
        beats_worker.close()

    results = run_js_attribution(node_exe, payload)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(results, indent=2), encoding='utf-8')

    # Summarize
    by_group = {}
    for r in results:
        g = r['group']
        by_group.setdefault(g, {'n': 0, 'alerted': 0, 'inFrame': 0, 'multiFace': 0, 'unknown': 0})
        by_group[g]['n'] += 1
        if r['alerts']:
            by_group[g]['alerted'] += 1
            src = r['alerts'][0]['source']
            by_group[g][src] += 1
    print(f'Evaluated {len(results)} runs (real videos + cross-room controls):')
    for g, s in sorted(by_group.items()):
        print(f'  {g:<24}: n={s["n"]:>2} | alerted={s["alerted"]:>2} | inFrame={s["inFrame"]:>2} | multiFace={s["multiFace"]:>2} | unknown={s["unknown"]:>2}')
    print('\nDetailed alerted real videos:')
    for r in results:
        if r['group'] != 'cross_room_control' and r['alerts']:
            print(f'  {r["group"]:<20} {r["id"]:<24} -> {r["alerts"]}')


if __name__ == '__main__':
    main()
