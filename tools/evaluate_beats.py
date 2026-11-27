"""Replay the published BEATs cry configuration unchanged on ESC and Donate-a-cry."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import subprocess
import time

import imageio_ffmpeg
import numpy as np

from cry_corpus import fetch
from cry_beats import BeatsCry, FILES
from cry_yamnet import CryModel

REPO = 'https://huggingface.co/manateelazycat/lzc-camera-crying-detect-assets/resolve/e94e9a882443d8aa971ec7879dba673d7227ed0b/'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('cache', type=Path)
    p.add_argument('--corpus', type=Path)
    p.add_argument('--yamnet', type=Path, required=True)
    args = p.parse_args()
    folder = args.cache
    corpus = args.corpus or folder / 'corpus'
    teacher = CryModel(args.yamnet)
    for ext in FILES:
        file = folder / ('beats-crying-2s.' + ext)
        if not file.exists():
            file.write_bytes(fetch(REPO + file.name))
    engine = BeatsCry(folder / 'beats-crying-2s.xml')
    groups = defaultdict(list)
    times = []
    for row in json.loads((corpus/'manifest.json').read_text()):
        if row['cohort'] == 'esc' and row['fold'] < 4:
            continue
        audio = subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-v', 'error', '-i',
                                         str(corpus / row['file']), '-ac', '1', '-ar', '16000', '-f', 's16le', '-'])
        # All hops are 48 frames. Snip edges makes every selected slice identical to
        # extracting 198 frames from the original overlapping two-second windows.
        bank = engine.features(audio)
        scores = []
        for i in range(0, (len(audio)//2-32000)//160 + 1, 48):
            start = time.perf_counter()
            score = float(engine.model(bank[None, i:i+198])[0].item())
            times.append((time.perf_counter()-start)*1000)
            scores.append(score)
        detected = any(sum(s >= .24 for s in scores[max(0, j-2):j+1]) >= 2 for j in range(len(scores)))
        early = any(teacher.score(audio[i:i+31200]) >= .10 for i in range(0, len(audio)-31200+1, 15600))
        groups[row['cohort'], row['label']].append((early, detected, early or detected))
    for group, predictions in groups.items():
        print(group, 'early, sustained, either', np.sum(predictions, axis=0).tolist(), '/', len(predictions))
    print('CPU inference p50/p95 ms', np.percentile(times, [50,95]).tolist())


if __name__ == '__main__':
    main()
