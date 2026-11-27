"""Đợt 2 Posture Benchmark: Compare MoveNet-Lightning (192px) vs YOLO11n-pose / YOLO11s-pose (640px)
with rotation-invariant canonical-torso features and 3-class (supine / side / prone) + unknown abstention.

Strict leave-source-out validation across:
- SMaL (300 mannequin poses x 3 covers = 900 frames, supine & side; grouped by pose_id)
- CribHD-C (supine + 4 prone frames)
- CDC static photos (4 prone + 3 upright/sitting non-prone)
- CDC-roll video (7 hand-labeled timestamps: t=1,2s supine; t=4,5,6,7s side; t=9s prone)
"""
import argparse
from collections import Counter
import json
from pathlib import Path
import time

import av
import numpy as np
from PIL import Image, ImageOps
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import StandardScaler
from sklearn.pipeline import make_pipeline

ROOT = Path(__file__).resolve().parents[1]

CDC_STATIC = {
    '2-months_Holds-head-up-when-on-tummy.png': 'prone',
    '4-months_-pushes-up-onto-elbows-forearms-when-on-tummy.png': 'prone',
    '6-Months_Reaches-to-grab-a-toy-she-wants.png': 'prone',
    '6-Months_Pushes-up-with-straight-arms-when-on-tummy.png': 'prone',
    '6-Months_Likes-to-look-at-self-in-a-mirror.png': 'other',
    '6-months_Leans-on-hands-to-support-herself-when-sitting.png': 'other',
    '9-Months_Sits-without-support.png': 'other',
}

CDC_ROLL_TIMES = [
    (1.0, 'supine'), (2.0, 'supine'),
    (4.0, 'side'), (5.0, 'side'), (6.0, 'side'), (7.0, 'side'),
    (9.0, 'prone'),
]


def load_roll_frames(video_path):
    frames = []
    targets = list(CDC_ROLL_TIMES)
    idx = 0
    with av.open(str(video_path)) as container:
        origin = None
        for frame in container.decode(video=0):
            if origin is None:
                origin = frame.time or 0.0
            t = (frame.time or 0.0) - origin
            if idx < len(targets) and t >= targets[idx][0]:
                frames.append((targets[idx][0], targets[idx][1], frame.to_image().convert('RGB')))
                idx += 1
                if idx >= len(targets):
                    break
    return frames


def extract_canonical_features(kpts_xyc, conf_thr=0.25):
    """Build rotation- & scale-invariant anatomical features from 17 COCO keypoints (x, y, conf) in [0,1].
    COCO order: 0:nose, 1:L_eye, 2:R_eye, 3:L_ear, 4:R_ear, 5:L_sh, 6:R_sh,
                7:L_el, 8:R_el, 9:L_wr, 10:R_wr, 11:L_hip, 12:R_hip, 13:L_kn, 14:R_kn, 15:L_an, 16:R_an.
    Returns (feature_vec, debug_dict) or (None, debug_dict) if torso not reliably detected.
    """
    xy = kpts_xyc[:, :2].astype(np.float64)
    c = kpts_xyc[:, 2].astype(np.float64)
    vis = c >= conf_thr

    sh_ok = vis[5] and vis[6]
    hip_ok = vis[11] and vis[12]
    torso_vis = int(vis[[5, 6, 11, 12]].sum())
    total_vis = int(vis.sum())
    if torso_vis < 3 or total_vis < 5:
        return None, {'torso_vis': torso_vis, 'total_vis': total_vis}

    # Estimate torso axis (hips -> shoulders)
    sh_pts = [xy[i] for i in (5, 6) if vis[i]]
    hip_pts = [xy[i] for i in (11, 12) if vis[i]]
    sh_mid = np.mean(sh_pts, axis=0)
    hip_mid = np.mean(hip_pts, axis=0)
    axis = sh_mid - hip_mid
    torso_len = float(np.linalg.norm(axis))
    if torso_len < 1e-3:
        return None, {'torso_vis': torso_vis, 'total_vis': total_vis}

    ey = axis / torso_len          # +Y points from hips -> shoulders
    ex = np.array([ey[1], -ey[0]]) # +X is 90° clockwise from +Y in image coords (viewer's right when head is up)
    origin = 0.5 * (sh_mid + hip_mid)

    # Project all 17 keypoints into canonical torso frame
    rel = xy - origin[None, :]
    cx = (rel @ ex) / torso_len
    cy = (rel @ ey) / torso_len

    # Key anatomical invariants:
    # 1. Shoulder width / torso length & chirality:
    #    In image coords (x right, y down), when head is UP (ey = (0,-1)), ex = (-1, 0) wait:
    #    Let's verify: if head is UP: sh=(0.5, 0.3), hip=(0.5, 0.7) -> axis=(0, -0.4), ey=(0, -1).
    #    ex = (ey[1], -ey[0]) = (-1, 0) -> points to viewer's LEFT.
    #    On a SUPINE baby facing camera (head up), baby's LEFT shoulder is on viewer's RIGHT -> rel_L_sh = (+dx, ...), so rel_L_sh @ ex < 0!
    #    Let's define ex_right = (-ey[1], ey[0]) so when head is UP (ey=(0,-1)), ex_right = (+1, 0) (viewer's RIGHT)!
    ex_r = np.array([-ey[1], ey[0]])
    cx = (rel @ ex_r) / torso_len
    # Now for SUPINE facing camera: L_shoulder (5) is at +x, R_shoulder (6) is at -x -> (cx[5] - cx[6]) > 0!
    # For PRONE facing away: L_shoulder (5) is at -x, R_shoulder (6) is at +x -> (cx[5] - cx[6]) < 0!
    sh_dx = float(cx[5] - cx[6]) if sh_ok else 0.0
    sh_dy = float(cy[5] - cy[6]) if sh_ok else 0.0
    sh_w = float(np.linalg.norm(xy[5] - xy[6]) / torso_len) if sh_ok else 0.0
    hip_dx = float(cx[11] - cx[12]) if hip_ok else 0.0
    hip_w = float(np.linalg.norm(xy[11] - xy[12]) / torso_len) if hip_ok else 0.0

    # Eye/ear chirality & face visibility
    eye_dx = float(cx[1] - cx[2]) if (vis[1] and vis[2]) else 0.0
    ear_dx = float(cx[3] - cx[4]) if (vis[3] and vis[4]) else 0.0
    face_conf = float(np.mean(c[[0, 1, 2]]))
    ear_conf = float(np.mean(c[[3, 4]]))
    sh_conf = float(np.mean(c[[5, 6]]))
    eye_asym = float(abs(c[1] - c[2]))
    ear_asym = float(abs(c[3] - c[4]))
    nose_cy = float(cy[0]) if vis[0] else 0.0
    nose_cx = float(cx[0]) if vis[0] else 0.0

    # Limb coordinates (zeroed if invisible) + confidences
    limb_feats = []
    for idx in range(17):
        limb_feats.extend([cx[idx] if vis[idx] else 0.0, cy[idx] if vis[idx] else 0.0, float(c[idx])])

    summary_feats = [
        sh_dx, sh_dy, sh_w, hip_dx, hip_w,
        eye_dx, ear_dx,
        face_conf, ear_conf, face_conf - ear_conf, face_conf - sh_conf,
        eye_asym, ear_asym, nose_cx, nose_cy,
        float(vis[0]), float(vis[1] and vis[2]), float(vis[1] ^ vis[2]), float(vis[3] ^ vis[4]),
    ]
    vec = np.array(summary_feats + limb_feats, dtype=np.float32)
    dbg = {
        'sh_dx': round(sh_dx, 3), 'sh_w': round(sh_w, 3), 'hip_dx': round(hip_dx, 3),
        'face_conf': round(face_conf, 3), 'ear_conf': round(ear_conf, 3),
        'eye_asym': round(eye_asym, 3), 'ear_asym': round(ear_asym, 3),
    }
    return vec, dbg


def run_yolo_pose(model_name, images):
    from ultralytics import YOLO
    model = YOLO(model_name)
    # Warmup
    model.predict(images[0], verbose=False, device='cpu')
    outputs = []
    times = []
    for im in images:
        t0 = time.perf_counter()
        res = model.predict(im, verbose=False, device='cpu')[0]
        dt = (time.perf_counter() - t0) * 1000.0
        times.append(dt)
        if res.keypoints is None or res.keypoints.xyn is None or len(res.keypoints.xyn) == 0:
            outputs.append(np.zeros((17, 3), dtype=np.float32))
        else:
            # Pick highest-confidence person detection
            xy = res.keypoints.xyn[0].cpu().numpy()
            cf = res.keypoints.conf[0].cpu().numpy()[:, None] if res.keypoints.conf is not None else np.ones((17, 1), np.float32)
            outputs.append(np.concatenate([xy, cf], axis=1))
    return outputs, times


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--models', nargs='+', default=['yolo11n-pose.pt', 'yolo11s-pose.pt'])
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()

    # 1. Load all datasets identically to existing KoBi benchmarks
    samples = []  # list of dicts: source, id, group_id, label, image

    # SMaL (300 poses x 3 covers; sample every 3rd pose = 100 poses x 3 covers = 300 frames for fast CPU run, or all 900?)
    # Wait: 300 frames at ~45ms = 13.5s, 900 frames = 40s! Let's run ALL 900 frames for exact apples-to-apples comparison!
    smal_dir = ROOT / '.local/infant-research'
    smal_labels = np.load(smal_dir / 'mannequin-labels.npy', allow_pickle=False)
    smal_map = {'back': 'supine', 'lside': 'side', 'rside': 'side'}
    with np.load(smal_dir / 'mannequin-color.npz', allow_pickle=False) as archive:
        for cover in archive.files:
            frames = archive[cover]
            for i in range(len(frames)):
                raw_lbl = str(smal_labels[i])
                lbl = smal_map.get(raw_lbl, raw_lbl)
                samples.append({
                    'source': f'SMaL/{cover}',
                    'domain': 'SMaL',
                    'id': i,
                    'group_id': f'SMaL:{i}',
                    'label': lbl,
                    'raw_label': raw_lbl,
                    'image': Image.fromarray(frames[i]).convert('RGB'),
                })

    # CribHD-C posture references from visual-scores.json
    vis_scores = json.loads((ROOT / '.local/observation-research/visual-scores.json').read_text(encoding='utf-8'))
    for row in vis_scores:
        if row['source'] == 'CribHD-C' and 'posture' in row['reference']:
            with Image.open(ROOT / '.local/face-check/crib' / f"cribhdc{row['id']:02}.jpg") as im:
                samples.append({
                    'source': 'CribHD-C',
                    'domain': 'CribHD-C',
                    'id': row['id'],
                    'group_id': f"CribHD-C:{row['id']}",
                    'label': row['reference']['posture'],
                    'image': ImageOps.exif_transpose(im).convert('RGB'),
                })

    # CDC static
    for name, lbl in CDC_STATIC.items():
        with Image.open(ROOT / '.local/observation-research/cdc' / name) as im:
            crop = im.crop((0, round(0.18 * im.height), im.width, round(0.82 * im.height))).convert('RGB')
            samples.append({
                'source': 'CDC',
                'domain': 'CDC',
                'id': name,
                'group_id': f'CDC:{name}',
                'label': lbl,
                'image': crop,
            })

    # CDC-roll video (7 timestamps)
    for t_s, lbl, im in load_roll_frames(ROOT / '.local/observation-research/cdc-roll.webm'):
        samples.append({
            'source': 'CDC-roll',
            'domain': 'CDC-roll',
            'id': f't={t_s:.0f}s',
            'group_id': 'CDC-roll',
            'label': lbl,
            'image': im,
        })

    print(f"Loaded {len(samples)} frames across domains: {Counter((s['domain'], s['label']) for s in samples)}", flush=True)
    images = [s['image'] for s in samples]

    summary = {}
    for model_name in args.models:
        print(f'\n=== Running {model_name} on {len(images)} frames ===', flush=True)
        kpts_list, times = run_yolo_pose(model_name, images)
        p50, p95 = np.percentile(times, [50, 95])
        print(f'Latency (CPU): median={p50:.1f} ms, p95={p95:.1f} ms', flush=True)

        # Feature extraction + keypoint availability + chirality inspection
        feats, dbgs = [], []
        avail = Counter()
        chirality = Counter()
        for s, kp in zip(samples, kpts_list):
            vec, dbg = extract_canonical_features(kp, conf_thr=0.25)
            feats.append(vec)
            dbgs.append(dbg)
            key = (s['source'], s['label'])
            avail[(key, 'total')] += 1
            if vec is not None:
                avail[(key, 'torso_ok')] += 1
                ch = 'pos(supine_like)' if dbg['sh_dx'] > 0.08 else ('neg(prone_like)' if dbg['sh_dx'] < -0.08 else 'narrow(side_like)')
                chirality[(s['domain'], s['label'], ch)] += 1

        print('Keypoint torso availability:')
        for (src, lbl) in sorted({(s['source'], s['label']) for s in samples}):
            tot = avail[((src, lbl), 'total')]
            ok = avail[((src, lbl), 'torso_ok')]
            print(f'  {src:<18} {lbl:<8}: {ok:>3}/{tot:<3} ({100*ok/tot:5.1f}%)')

        print('Anatomical shoulder chirality (zero-shot, sh_dx = L_sh - R_sh in canonical frame):')
        for dom in ('SMaL', 'CribHD-C', 'CDC', 'CDC-roll'):
            for lbl in ('supine', 'side', 'prone', 'other'):
                c_pos = chirality[(dom, lbl, 'pos(supine_like)')]
                c_nar = chirality[(dom, lbl, 'narrow(side_like)')]
                c_neg = chirality[(dom, lbl, 'neg(prone_like)')]
                if c_pos + c_nar + c_neg:
                    print(f'  {dom:<10} {lbl:<8}: pos(sup)={c_pos:>3} | narrow(side)={c_nar:>3} | neg(prone)={c_neg:>3}')

        # Print CDC-roll per-second diagnostics!
        print('CDC-roll per-second canonical diagnostics:')
        for s, vec, dbg in zip(samples, feats, dbgs):
            if s['domain'] == 'CDC-roll':
                print(f"  {s['id']:<5} gt={s['label']:<7} torso={'OK' if vec is not None else 'NONE':<4} dbg={dbg}")

        # Strict Leave-Source-Out 3-class (supine / side / prone) + unknown abstention
        # Valid 3-class items (exclude CDC 'other' from training, evaluate 'other' as non-prone control!)
        valid_idx = [i for i, (s, v) in enumerate(zip(samples, feats)) if v is not None]
        X_all = np.stack([feats[i] for i in valid_idx])
        meta_valid = [samples[i] for i in valid_idx]

        # Test leave-one-domain-out for each prone-bearing domain: CDC, CribHD-C, CDC-roll (plus SMaL 50% pose holdout)
        lodo_report = {}
        for held_domain in ('CDC', 'CribHD-C', 'CDC-roll'):
            train_mask = np.array([
                (m['domain'] != held_domain)
                and (m['label'] in ('supine', 'side', 'prone'))
                and not (m['domain'] == 'SMaL' and (m['id'] % 2 == 0))
                for m in meta_valid
            ])
            test_mask = np.array([
                (m['domain'] == held_domain) or (m['domain'] == 'SMaL' and (m['id'] % 2 == 0))
                for m in meta_valid
            ])
            y_train = np.array([meta_valid[i]['label'] for i in np.flatnonzero(train_mask)])
            if len(set(y_train)) < 3:
                continue
            clf = make_pipeline(StandardScaler(), LogisticRegression(C=1.0, max_iter=1000, class_weight='balanced'))
            clf.fit(X_all[train_mask], y_train)
            classes = list(clf.classes_)
            probs = clf.predict_proba(X_all[test_mask])

            dom_res = {}
            for thr in (0.50, 0.70, 0.85):
                cm = Counter()
                for idx_t, pr in zip(np.flatnonzero(test_mask), probs):
                    m = meta_valid[idx_t]
                    best_i = int(np.argmax(pr))
                    pred = classes[best_i] if pr[best_i] >= thr else 'unknown'
                    cm[(m['domain'], m['label'], pred)] += 1
                dom_res[str(thr)] = {f'{d}|{gt}->{p}': cnt for (d, gt, p), cnt in sorted(cm.items())}
            lodo_report[held_domain] = dom_res
            print(f'LODO held-out={held_domain} (thr=0.70):')
            for k, v in dom_res['0.7'].items():
                print(f'  {k:<32}: {v}')

        summary[model_name] = {
            'latency_p50_p95_ms': [round(float(p50), 1), round(float(p95), 1)],
            'availability': {f'{src}|{lbl}|{k}': v for ((src, lbl), k), v in sorted(avail.items())},
            'chirality': {f'{d}|{l}|{ch}': v for (d, l, ch), v in sorted(chirality.items())},
            'lodo': lodo_report,
        }

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(f'\nSaved -> {args.out}')


if __name__ == '__main__':
    main()
