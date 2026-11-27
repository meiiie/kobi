"""Compare Liquid d1 decisions on KoBi's fixed observations and causal video clips."""
import argparse
import base64
import csv
import hashlib
import io
import math
from pathlib import Path
import time

import numpy as np
from PIL import Image, ImageOps

from crib_vlm import local_model_server
from evaluate_crib_decisions import QUESTIONS, frames_at, samples


def picture(image):
    image = image.copy()
    image.thumbnail((512, 512), Image.Resampling.LANCZOS)
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    return 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')


def past_second(movie, end):
    return [picture(image) for _, image in frames_at(movie, [end - offset for offset in (.75, .5, .25, 0)])]


def cases(local):
    for source, ident, axis, label, image in samples(local):
        yield source, ident, axis, label, [picture(image)]
    # Same negative posture controls as the earlier Qwen audit, across three cover conditions.
    labels = np.load(local / 'infant-research/mannequin-labels.npy', allow_pickle=False)
    with np.load(local / 'infant-research/mannequin-color.npz', allow_pickle=False) as images:
        for cover in images.files:
            frames = images[cover]
            for position, label in [('back','supine'), ('lside','side'), ('rside','side')]:
                for i in np.flatnonzero(labels == position)[::34]:
                    yield 'SMaL/'+cover, int(i), 'posture', label, [picture(Image.fromarray(frames[i]))]
    movie = local / 'observation-research/cdc-roll.webm'
    for end, label in [(1,'supine'), (2,'supine'), (4,'side'), (5,'side'), (6,'side'), (7,'side'), (9,'prone')]:
        yield 'CDC-video', end, 'posture', label, past_second(movie, end)


def transfer_cases(local):
    manifest = Path(__file__).resolve().parents[1] / 'docs/model-results-2026-11-25/d1-transfer-inputs.csv'
    with manifest.open(encoding='utf-8', newline='') as file:
        for row in csv.DictReader(file):
            path = local / row['path']
            if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
                raise ValueError('Unexpected input for ' + row['sample'])
            with Image.open(path) as source:
                image = ImageOps.exif_transpose(source).convert('RGB')
                if row['source'] == 'CDC-posture':
                    image = image.crop((0, round(.18*image.height), image.width, round(.82*image.height)))
                yield row['source'], row['sample'], 'posture', row['reference'], [picture(image)]


def decide(post, media, axis, reverse):
    instruction, options = QUESTIONS[axis]
    if len(media) > 1:
        instruction += ' The pictures are in time order. Answer for the last picture.'
    criteria = dict(reversed(list(options.items()))) if reverse else options
    start = time.perf_counter()
    reply = post('/v1/systemone', {'state':None, 'files':media, 'questions':{
        axis:{'type':'choice', 'instructions':instruction, 'criteria':criteria}}})
    elapsed_ms = round((time.perf_counter()-start)*1000)
    answer = reply['answers'][axis]
    probabilities = answer['probabilities']
    if (set(probabilities) != set(options) or not all(0 <= p <= 1 for p in probabilities.values())
            or not math.isclose(sum(probabilities.values()), 1, abs_tol=.001)
            or probabilities[answer['choice']] < max(probabilities.values())-1e-5
            or reply['usage']['output_tokens'] != 0):
        raise ValueError('Invalid decision probabilities or unexpected generated tokens')
    return answer['choice'], probabilities[answer['choice']], elapsed_ms


def confirm(post, media, axis):
    target = 'Is a baby or training doll present in the picture?'
    condition = ('Does a physical object overlap the nose or mouth of the baby or training doll?'
                 if axis == 'face' else 'Is the baby or training doll lying on its stomach?')
    if len(media) > 1:
        suffix = ' The pictures are in time order. Answer for the last picture.'
        target += suffix
        condition += suffix
    start = time.perf_counter()
    response = post('/v1/systemone', {'state':None, 'files':media, 'questions':{
        'target':{'type':'noul','instructions':target}, 'condition':{'type':'noul','instructions':condition}}})
    elapsed = round((time.perf_counter()-start)*1000)
    scores = [response['answers'][key]['noul'] for key in ('target','condition')]
    if response['usage']['output_tokens'] != 0 or not all(0 <= v <= 1 for v in scores):
        raise ValueError('Invalid binary decisions')
    return scores[0], scores[1], elapsed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--local', type=Path, default=Path('.local'))
    parser.add_argument('--device', default='Vulkan1')
    parser.add_argument('--transfer', action='store_true', help='Use the 45 previously labelled posture photos')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    directory = args.local / 'decision-research/d1-2B'
    server = args.local / 'observation-research/qwen/llama-server.exe'
    extra = ['-c','8192','-b','8192','-ub','8192','--image-max-tokens','4096',
             '-ngl','0' if args.device == 'none' else '12','-t','4','-tb','6']
    rows = []
    with local_model_server(server, directory/'d1-2B-F16.gguf', directory/'mmproj-d1-2B-F16.gguf',
                            args.device, extra) as post:
        inputs = transfer_cases(args.local) if args.transfer else cases(args.local)
        for source, sample, axis, reference, media in inputs:
            row = dict(source=source, sample=sample, axis=axis, reference=reference)
            for suffix, reverse in [('', False), ('_reverse', True)]:
                result, probability, elapsed = decide(post, media, axis, reverse)
                row.update({f'choice{suffix}':result, f'probability{suffix}':probability, f'ms{suffix}':elapsed})
            row['p_target'], row['p_condition'], row['binary_ms'] = confirm(post, media, axis)
            rows.append(row)
            print(source, sample, reference, row['choice'], row['choice_reverse'], flush=True)
    expected = 45 if args.transfer else 55
    if len(rows) != expected:
        raise ValueError(f'Expected {expected} fixed cases, scored {len(rows)}')
    with args.out.open('w', encoding='utf-8', newline='') as output:
        writer = csv.DictWriter(output, fieldnames=rows[0])
        writer.writeheader()
        writer.writerows(rows)


if __name__ == '__main__':
    main()
