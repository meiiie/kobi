"""Evaluate SSLAM_AS2M_Finetuned (2s causal window, 480ms hop, 2/3 sustained rule) on ALL 41 SHA-256 verified real videos
(16 AVE cry, 18 AVE non-cry, 4 Wikimedia Commons, 3 PLOS) to verify zero false alarms on speech/babbling/cats/barking
and recall vs BEATs baseline."""
import csv
import hashlib
import json
from pathlib import Path

from evaluate_sslam_room import SSLAMScorer, decode_16k_f32, sliding_windows, sustained_hit

ROOT = Path(__file__).resolve().parents[1]


def first_sustained_time(scores, thr):
    recent = []
    for i, s in enumerate(scores):
        recent = (recent + [s >= thr])[-3:]
        if sum(recent) >= 2:
            return round((32000 + i * 7680) / 16000.0, 2)
    return None


def main():
    scorer = SSLAMScorer(ROOT / '.local/infant-research/sslam-as2m', target_frames=208)
    video_dirs = [ROOT / '.local/ave-replay/clips', ROOT / '.local/plos-replay/clips', ROOT / '.local/commons-replay/clips']
    sha_map = {}
    for vd in video_dirs:
        if vd.is_dir():
            for f in sorted(vd.iterdir()):
                if f.is_file():
                    sha_map[hashlib.sha256(f.read_bytes()).hexdigest()] = f

    rows_data = []
    with (ROOT / 'docs/real-video-results.csv').open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    for idx, row in enumerate(rows, 1):
        path = sha_map[row['media_sha256']]
        wav = decode_16k_f32(path)
        wins = sliding_windows(wav, win=32000, hop=7680)
        p3, pb = scorer.score_batch(wins)
        label = row['source_label']
        is_cry = ('cry' in label.lower()) or ('khóc' in label.lower())
        rows_data.append({
            'corpus': row['corpus'],
            'video_id': row['video_id'],
            'label': label,
            'is_cry': is_cry,
            'max_3': round(float(p3.max()), 4),
            'max_baby': round(float(pb.max()), 4),
            's3': [round(float(x), 4) for x in p3],
            'sb': [round(float(x), 4) for x in pb],
        })
        if idx % 10 == 0 or idx == len(rows):
            print(f'  Scored {idx}/{len(rows)} real videos...', flush=True)

    print('\n=== SSLAM ON 41 REAL VIDEOS (2/3 sustained, 2s causal, 480ms hop) ===')
    for mode, key in [('baby_cry_only (idx 23)', 'sb'), ('3-class (cry/sob/whimper)', 's3')]:
        print(f'\nMode: {mode}')
        for thr in (0.05, 0.08, 0.10, 0.12, 0.15, 0.20):
            ave_cry = [r for r in rows_data if r['corpus'] == 'ave' and r['is_cry']]
            ave_neg = [r for r in rows_data if r['corpus'] == 'ave' and not r['is_cry']]
            com_cry = [r for r in rows_data if r['corpus'] == 'commons' and r['is_cry']]
            com_neg = [r for r in rows_data if r['corpus'] == 'commons' and not r['is_cry']]
            plos_cry = [r for r in rows_data if r['corpus'] == 'plos' and r['is_cry']]
            plos_neg = [r for r in rows_data if r['corpus'] == 'plos' and not r['is_cry']]
            hit = lambda grp: sum(1 for r in grp if sustained_hit(r[key], thr))
            neg_ids = [r['video_id'] for r in (ave_neg + com_neg + plos_neg) if sustained_hit(r[key], thr)]
            print(f'  thr={thr:.2f} | AVE_cry={hit(ave_cry):>2}/16 | AVE_neg_FP={hit(ave_neg)}/18 | '
                  f'Commons_cry={hit(com_cry)}/1 | PLOS_cry={hit(plos_cry)}/1 | '
                  f'Other_neg_FP={hit(com_neg)+hit(plos_neg)}/5 {neg_ids}')

    print('\nMax scores on all non-cry real videos (sorted desc by baby_cry):')
    for r in sorted([x for x in rows_data if not x['is_cry']], key=lambda x: -x['max_baby'])[:10]:
        print(f"  {r['corpus']:<8} {r['video_id']:<16} ({r['label']:<28}) max_baby={r['max_baby']:.4f} max_3={r['max_3']:.4f}")

    out = ROOT / 'docs/model-results-2026-11-27/sslam-real-videos.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(rows_data, indent=2), encoding='utf-8')
    print(f'\nSaved -> {out}')


if __name__ == '__main__':
    main()
