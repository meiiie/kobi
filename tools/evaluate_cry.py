"""Calibrate on ESC folds 1–3, then replay the frozen rule on unseen cohorts."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import time

import imageio_ffmpeg
import numpy as np

from cry_yamnet import CryModel, PCM_BYTES
from cry_specialist import CrySpecialist


def extract(corpus, teacher, student, output):
    teacher, student = CryModel(teacher), CrySpecialist(student)
    times = []
    result = []
    for row in json.loads((corpus / 'manifest.json').read_text()):
        path = corpus / row['file']
        if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError(path.name)
        pcm = subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-v', 'error',
                                      '-i', str(path), '-ac', '1', '-ar', '16000', '-f', 's16le', '-'])
        scores = {}
        # Exact worklet offsets, including the original disjoint-window baseline.
        for hop in (7800, 15600):
            for start in range(0, (len(pcm) - PCM_BYTES) // 2 + 1, hop):
                if start not in scores:
                    window = pcm[start * 2:start * 2 + PCM_BYTES]
                    then = time.perf_counter()
                    a = teacher.score(window)
                    mid = time.perf_counter()
                    b = student.score(window)
                    end = time.perf_counter()
                    times.append([(mid - then) * 1000, (end - mid) * 1000])
                    scores[start] = [a, b]
        result.append({**row, 'duration': len(pcm) / 32000, 'scores': list(scores.values())})
    output.write_text(json.dumps(result), encoding='utf8')
    print('inference ms teacher/student p50/p95', np.percentile(times, [50, 95], axis=0).tolist())


def first_event(row, rule):
    teacher, student, count, stride = rule
    high = 0
    for i, (a, b) in enumerate(row['scores'][::stride]):
        above = (teacher is not None and a >= teacher) or (student is not None and b >= student)
        high = high + 1 if above else 0
        if high >= count:
            return 0.975 + i * 0.4875 * stride
    return None


def metrics(rows, rule):
    tp = fp = 0
    pos = sum(r['label'] for r in rows)
    first = []
    for r in rows:
        t = first_event(r, rule)
        if t is not None:
            if r['label']:
                tp += 1
                first.append(t)
            else:
                fp += 1
    return dict(tp=tp, pos=pos, fp=fp, neg=len(rows)-pos,
                median_seconds_from_clip_start=statistics.median(first) if first else None)


def calibrate(rows):
    rows = [r for r in rows if r['cohort'] == 'esc' and r['fold'] in (1, 2, 3)]
    best = {}
    for a in [None, .06, .10, .15, .20, .25, .35, .50]:
        for b in [None, .025, .047, .08, .12, .20, .30]:
            if a is None and b is None:
                continue
            family = 'student' if a is None else 'teacher' if b is None else 'union'
            for count in [1, 2, 3]:
                rule = [a, b, count, 1]
                m = metrics(rows, rule)
                if m['fp'] > .01 * m['neg']:
                    continue
                rank = (m['tp'], -m['fp'], -m['median_seconds_from_clip_start'] if m['tp'] else -99,
                        int(b is None), int(a is None), a or 0, b or 0)
                for key in [family, 'selected']:
                    if key not in best or rank > best[key][0]:
                        best[key] = rank, rule
    return {key: rule for key, (_, rule) in best.items()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('scores', type=Path)
    p.add_argument('rules', type=Path)
    p.add_argument('--corpus', type=Path)
    p.add_argument('--teacher', type=Path)
    p.add_argument('--student', type=Path)
    p.add_argument('--calibrate', action='store_true')
    args = p.parse_args()
    if args.corpus:
        extract(args.corpus, args.teacher, args.student, args.scores)
    rows = json.loads(args.scores.read_text())
    if args.calibrate:
        rules = calibrate(rows)
        args.rules.write_text(json.dumps(rules, indent=2))
        print('Dev rules', rules)
        return
    rules = json.loads(args.rules.read_text())
    rules = {'baseline': [.35, None, 2, 2], **rules}
    for name, cohort in [('dev', [r for r in rows if 1 <= r['fold'] <= 3]),
                         ('original-test', [r for r in rows if r['fold'] >= 4 and r['original']]),
                         ('expanded-test', [r for r in rows if r['fold'] >= 4]),
                         ('donate', [r for r in rows if r['cohort'] == 'donate'])]:
        print(name, {k: metrics(cohort, v) for k, v in rules.items()})


if __name__ == '__main__':
    main()
