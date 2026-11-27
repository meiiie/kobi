"""Paired, local forced-choice test of Laya and OCRia on published KoBi reference frames."""
import argparse
import base64
from contextlib import ExitStack
import hashlib
import io
import json
from pathlib import Path
import time

import av
from PIL import Image, ImageOps


QUESTIONS = {
    'posture': ('Which posture is directly visible for the baby or training doll?', {
        'prone': 'Lying on the stomach', 'supine': 'Lying on the back',
        'side': 'Lying on one side', 'upright': 'Sitting, standing or being held',
        'unknown': 'No baby or training doll, or insufficient visual evidence'}),
    'face': ('What is visible at the nose and mouth of the baby or training doll?', {
        'visible': 'Both nose and mouth are visible', 'cover': 'An object overlaps the nose or mouth',
        'away': 'The face is turned away from the camera',
        'unknown': 'No baby or training doll, or insufficient visual evidence'})
}
INPUT_HASHES = Path(__file__).resolve().parents[1] / 'docs/model-results-2026-11-25/inputs.sha256'


def frames_at(path, seconds):
    with av.open(str(path)) as video:
        times = iter(seconds)
        target = next(times)
        origin = None
        for frame in video.decode(video=0):
            if origin is None:
                origin = frame.time
            if frame.time-origin >= target:
                yield target, frame.to_image()
                target = next(times, None)
                if target is None:
                    return
    raise ValueError('Missing test frame in ' + path.name)


def samples(local):
    for line in INPUT_HASHES.read_text(encoding='ascii').splitlines():
        digest, name = line.split('  ', 1)
        if hashlib.sha256((local / name).read_bytes()).hexdigest() != digest:
            raise ValueError('Unexpected benchmark input: ' + name)
    movie = local / 'observation-research/cdc-roll.webm'
    labels = {1:'supine', 2:'supine', 4:'side', 5:'side', 6:'side', 7:'side', 9:'prone'}
    for sec, im in frames_at(movie, labels):
        yield 'CDC-roll', sec, 'posture', labels[sec], im
    for name in ('akiyo-sideways.mp4', 'flower-silent.mp4'):
        _, im = next(frames_at(local / 'camera-visual-check/clips' / name, [2]))
        yield 'control', name, 'posture', 'unknown', im
    groups = {'cover':[60,70,80,85,100], 'visible':[0,20,45,65,105], 'away':[30,115]}
    for state, ids in groups.items():
        for i in ids:
            with Image.open(local / 'face-check/crib' / f'cribhdc{i:02}.jpg') as im:
                yield 'CribHD-C', i, 'face', state, ImageOps.exif_transpose(im).convert('RGB')


def laya_reader(engine_path, backbone):
    import laya
    agent = laya.Agent(vegaml=str(engine_path) if engine_path else True, backbone=backbone, device='cpu')
    def predict(im, axis, reverse=False):
        instruction, options = QUESTIONS[axis]
        if reverse:
            options = dict(reversed(list(options.items())))
        result = agent.predict(image=im, questions={axis:{'type':'choice', 'instructions':instruction,
                                                           'criteria':options}})
        assert result['modality'] == 'image'
        answer = result['answers'][axis]
        return {'choice':answer['choice'], 'route':answer['route'], 'abstain':answer['abstain'],
                'prediction_set':answer['prediction_set']}
    return predict


def ocria_reader(path):
    import torch
    from transformers import AutoModelForImageTextToText, AutoProcessor
    processor = AutoProcessor.from_pretrained(path, local_files_only=True)
    model = AutoModelForImageTextToText.from_pretrained(path, dtype=torch.bfloat16, local_files_only=True).eval()
    def predict(im, axis):
        instruction, options = QUESTIONS[axis]
        letters = 'ABCDE'[:len(options)]
        prompt = instruction + '\n' + '\n'.join(f'{l}. {desc}' for l,desc in zip(letters,options.values()))
        prompt += '\nAnswer with one letter only.'
        tokens = [processor.tokenizer.encode(l, add_special_tokens=False) for l in letters]
        if any(len(t) != 1 for t in tokens):
            raise ValueError('Expected one token per option')
        content = [{'type':'image','image':im}, {'type':'text','text':prompt}]
        batch = processor.apply_chat_template([{'role':'user','content':content}], tokenize=True,
                    return_dict=True, return_tensors='pt', add_generation_prompt=True, enable_thinking=False)
        with torch.inference_mode():
            scores = model(**batch, logits_to_keep=1, use_cache=False).logits[0,-1]
        choice = int(scores[[t[0] for t in tokens]].argmax())
        return {'choice':list(options)[choice], 'unconstrained_first_token_is_option':
                int(scores.argmax()) in [t[0] for t in tokens]}
    return predict


def ocria_gguf_reader(complete):
    def predict(im, axis, reverse=False):
        question, options = QUESTIONS[axis]
        if reverse:
            options = dict(reversed(list(options.items())))
        letters = 'ABCDE'[:len(options)]
        prompt = question + '\n' + '\n'.join(f'{k}. {v}' for k,v in zip(letters, options.values()))
        buffer = io.BytesIO()
        im.save(buffer, format='PNG')
        image_url = 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')
        message = [{'type':'image_url', 'image_url':{'url':image_url}},
                   {'type':'text','text':prompt + '\nAnswer with one letter only.'}]
        body = {'messages':[{'role':'user','content':message}], 'max_tokens':1, 'temperature':0,
                'seed':1, 'chat_template_kwargs':{'enable_thinking':False}}
        first = (complete(body)['message'].get('content') or '').strip()
        valid = first in list(letters)
        if not valid:
            body['grammar'] = 'root ::= ' + ' | '.join(json.dumps(k) for k in letters)
            first = (complete(body)['message'].get('content') or '').strip()
        if first not in list(letters):
            raise ValueError('The local engine failed to return a permitted label')
        return {'choice':list(options)[letters.index(first)], 'unconstrained_first_token_is_option':valid}
    return predict


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('engine', choices=['laya','ocria','ocria-gguf'])
    p.add_argument('--local', type=Path, default=Path('.local'))
    p.add_argument('--weights', type=Path)
    p.add_argument('--backbone')
    p.add_argument('--server', type=Path)
    p.add_argument('--projector', type=Path)
    p.add_argument('--out', type=Path, required=True)
    args = p.parse_args()
    with ExitStack() as stack:
        if args.engine=='ocria-gguf':
            if not all([args.server,args.weights,args.projector]):
                p.error('ocria-gguf requires --server, --weights and --projector')
            from crib_vlm import local_completion
            complete = stack.enter_context(local_completion(args.server,args.weights,args.projector,'none',
                                          ['-ngl','0','--no-mmproj-offload','-t','4','-tb','6']))
            predict = ocria_gguf_reader(complete)
        else:
            import torch
            torch.set_num_threads(4)
            predict = laya_reader(args.weights,args.backbone) if args.engine=='laya' else ocria_reader(args.weights)
        rows = []
        for source, ident, axis, ref, im in samples(args.local):
            im.thumbnail((512,512),Image.Resampling.LANCZOS)
            start = time.monotonic()
            result = predict(im, axis)
            elapsed_ms = round(1000*(time.monotonic()-start))
            if args.engine in ('ocria-gguf','laya'):
                repeat = predict(im, axis, reverse=True)
                result['reversed_choice'] = repeat['choice']
                if args.engine == 'laya':
                    result['reversed_route'] = repeat['route']
                    result['reversed_abstain'] = repeat['abstain']
                else:
                    result['reversed_first_token_is_option'] = repeat['unconstrained_first_token_is_option']
            assert result['choice'] in QUESTIONS[axis][1]
            rows.append(dict(source=source, sample=ident, axis=axis, reference=ref,
                             elapsed_ms=elapsed_ms, **result))
            print(source,ident,ref,result, flush=True)
        assert len(rows)==21
        args.out.write_text(json.dumps(rows, indent=1), encoding='utf-8')
