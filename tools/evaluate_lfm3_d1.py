"""Compare four KoBi causal configurations:
  A. d1-2B alone
  B. LFM3-VL-2B alone
  C. LFM3-VL-2B causal visual observations -> d1-2B decision
  D. YuNet head crop + full scene -> d1-2B decision (no VL text)
"""
import argparse
import base64
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import statistics
import time

import numpy as np
from PIL import Image, ImageOps

from crib_vlm import local_completion, local_model_server
from evaluate_crib_decisions import QUESTIONS, frames_at, samples
from evaluate_d1 import confirm as d1_confirm, decide as d1_decide, picture, transfer_cases


VL_OBSERVE_PROMPTS = {
    'face': (
        'You are a factual camera observer for a crib monitor. Look carefully at the image(s). '
        'If multiple images are shown, they are in chronological order ending at the current frame. '
        'In 2-3 short factual sentences, describe ONLY what is directly visible in the current frame: '
        '(1) whether a baby or training doll is present, '
        '(2) whether the face is facing the camera or turned away, '
        '(3) whether both nose and mouth are clearly visible or whether a physical object (blanket, cloth, toy, hand) overlaps the nose or mouth. '
        'Do not guess hidden parts. Be concise.'
    ),
    'posture': (
        'You are a factual camera observer for a crib monitor. Look carefully at the image(s). '
        'If multiple images are shown, they are in chronological order ending at the current frame. '
        'In 2-3 short factual sentences, describe ONLY what is directly visible up to the final frame: '
        '(1) whether a baby or training doll is present, '
        '(2) how the torso/chest/back is oriented relative to the surface (lying on back, lying on side, lying flat on stomach/abdomen, or sitting/held upright), '
        '(3) if multiple frames are shown, whether and how the trunk rotated across frames into the final posture. '
        'Distinguish lying on the side from lying flat on the stomach. Be concise.'
    ),
}


def raw_cases(local, transfer=False):
    """Yield (source, sample_id, axis, reference, pil_images_list)."""
    if transfer:
        manifest = Path(__file__).resolve().parents[1] / 'docs/model-results-2026-11-25/d1-transfer-inputs.csv'
        with manifest.open(encoding='utf-8', newline='') as f:
            for row in csv.DictReader(f):
                path = local / row['path']
                if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
                    raise ValueError('Unexpected input for ' + row['sample'])
                with Image.open(path) as src:
                    im = ImageOps.exif_transpose(src).convert('RGB')
                    if row['source'] == 'CDC-posture':
                        im = im.crop((0, round(.18 * im.height), im.width, round(.82 * im.height)))
                    yield row['source'], row['sample'], 'posture', row['reference'], [im]
        return

    for source, ident, axis, label, im in samples(local):
        yield source, str(ident), axis, label, [im]

    labels = np.load(local / 'infant-research/mannequin-labels.npy', allow_pickle=False)
    with np.load(local / 'infant-research/mannequin-color.npz', allow_pickle=False) as images:
        for cover in images.files:
            frames = images[cover]
            for position, label in [('back', 'supine'), ('lside', 'side'), ('rside', 'side')]:
                for i in np.flatnonzero(labels == position)[::34]:
                    yield 'SMaL/' + cover, str(int(i)), 'posture', label, [Image.fromarray(frames[i])]

    movie = local / 'observation-research/cdc-roll.webm'
    for end, label in [(1, 'supine'), (2, 'supine'), (4, 'side'), (5, 'side'), (6, 'side'), (7, 'side'), (9, 'prone')]:
        ims = [im for _, im in frames_at(movie, [end - off for off in (.75, .5, .25, 0)])]
        yield 'CDC-video', str(end), 'posture', label, ims


def letterbox_rgb(im, edge=320):
    w, h = im.size
    scale = edge / max(w, h)
    nw, nh = max(1, round(w * scale)), max(1, round(h * scale))
    canvas = Image.new('RGB', (edge, edge), (0, 0, 0))
    dx, dy = (edge - nw) // 2, (edge - nh) // 2
    canvas.paste(im.resize((nw, nh), Image.Resampling.BILINEAR), (dx, dy))
    return np.asarray(canvas, dtype=np.uint8), dx, dy, nw, nh


def unletterbox(box, w, h, edge=320):
    scale = edge / max(w, h)
    nw, nh = w * scale, h * scale
    dx, dy = (edge - nw) / 2.0, (edge - nh) / 2.0
    x, y, u, v, score = box
    x0 = max(0.0, min(1.0, (x * edge - dx) / nw))
    y0 = max(0.0, min(1.0, (y * edge - dy) / nh))
    x1 = max(0.0, min(1.0, (u * edge - dx) / nw))
    y1 = max(0.0, min(1.0, (v * edge - dy) / nh))
    return [x0, y0, x1, y1, float(score)]


def crop_head(im, box, pad=0.6):
    w, h = im.size
    x0, y0, x1, y1 = box[:4]
    bw, bh = (x1 - x0) * w, (y1 - y0) * h
    cx, cy = ((x0 + x1) / 2.0) * w, ((y0 + y1) / 2.0) * h
    side = max(bw, bh) * (1.0 + 2.0 * pad)
    side = max(side, 0.25 * min(w, h))
    left = max(0, int(round(cx - side / 2.0)))
    top = max(0, int(round(cy - side / 2.0)))
    right = min(w, int(round(cx + side / 2.0)))
    bottom = min(h, int(round(cy + side / 2.0)))
    if right - left < 16 or bottom - top < 16:
        return None
    return im.crop((left, top, right, bottom))


def extract_yunet_boxes(local, yunet_path, out_path, transfer=False):
    from face_yunet import YuNet
    detector = YuNet(yunet_path)
    result = {}
    found = 0
    total = 0
    for source, sid, axis, ref, ims in raw_cases(local, transfer=transfer):
        key = f'{source}|{sid}|{axis}'
        im = ims[-1]
        rgb, *_ = letterbox_rgb(im, 320)
        t0 = time.perf_counter()
        boxes = detector.boxes(rgb)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        norm = [unletterbox(b, im.width, im.height, 320) for b in boxes]
        result[key] = {'boxes': norm, 'ms': ms, 'count': len(norm)}
        total += 1
        if norm:
            found += 1
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2), encoding='utf-8')
    print(f'YuNet extracted {found}/{total} faces -> {out_path}')


def vl_choose(complete, media, axis, reverse):
    instruction, options = QUESTIONS[axis]
    if len(media) > 1:
        instruction += ' The pictures are in time order. Answer for the last picture.'
    opts = dict(reversed(list(options.items()))) if reverse else options
    letters = 'ABCDE'[:len(opts)]
    prompt = instruction + '\n' + '\n'.join(f'{k}. {v}' for k, v in zip(letters, opts.values()))
    prompt += '\nRespond with a single option letter only (e.g., A).'
    content = [{'type': 'image_url', 'image_url': {'url': url}} for url in media]
    content.append({'type': 'text', 'text': prompt})
    body = {
        'messages': [{'role': 'user', 'content': content}],
        'max_tokens': 4,
        'temperature': 0,
        'seed': 1,
        'chat_template_kwargs': {'enable_thinking': False},
    }
    t0 = time.perf_counter()
    raw = (complete(body)['message'].get('content') or '').strip()
    elapsed_ms = round((time.perf_counter() - t0) * 1000)
    first = raw[:1].upper() if raw else ''
    format_ok = (raw in list(letters))
    if first not in list(letters):
        body['grammar'] = 'root ::= ' + ' | '.join(json.dumps(k) for k in letters)
        body['max_tokens'] = 1
        t1 = time.perf_counter()
        forced = (complete(body)['message'].get('content') or '').strip()
        elapsed_ms += round((time.perf_counter() - t1) * 1000)
        first = forced
    if first not in list(letters):
        raise ValueError(f'LFM3-VL failed to return valid option: raw={raw!r}')
    return list(opts)[letters.index(first)], format_ok, raw, elapsed_ms


def vl_observe(complete, media, axis):
    content = [{'type': 'image_url', 'image_url': {'url': url}} for url in media]
    content.append({'type': 'text', 'text': VL_OBSERVE_PROMPTS[axis]})
    body = {
        'messages': [{'role': 'user', 'content': content}],
        'max_tokens': 110,
        'temperature': 0,
        'seed': 1,
        'chat_template_kwargs': {'enable_thinking': False},
    }
    t0 = time.perf_counter()
    reply = complete(body)
    elapsed_ms = round((time.perf_counter() - t0) * 1000)
    text = (reply['message'].get('content') or '').strip().replace('\n', ' ')
    return text, elapsed_ms


def d1_decide_with_state(post, media, axis, reverse, state_text=None, extra_instruction=''):
    instruction, options = QUESTIONS[axis]
    if len(media) > 1 and not extra_instruction:
        instruction += ' The pictures are in time order. Answer for the last picture.'
    elif extra_instruction:
        instruction += ' ' + extra_instruction
    criteria = dict(reversed(list(options.items()))) if reverse else options
    start = time.perf_counter()
    reply = post('/v1/systemone', {
        'state': state_text,
        'files': media,
        'questions': {axis: {'type': 'choice', 'instructions': instruction, 'criteria': criteria}},
    })
    elapsed_ms = round((time.perf_counter() - start) * 1000)
    answer = reply['answers'][axis]
    probabilities = answer['probabilities']
    if (set(probabilities) != set(options) or not all(0 <= p <= 1 for p in probabilities.values())
            or not math.isclose(sum(probabilities.values()), 1, abs_tol=.001)
            or probabilities[answer['choice']] < max(probabilities.values()) - 1e-5
            or reply['usage']['output_tokens'] != 0):
        raise ValueError('Invalid decision probabilities or unexpected generated tokens')
    return answer['choice'], probabilities[answer['choice']], elapsed_ms


def d1_confirm_with_state(post, media, axis, state_text=None, extra_suffix=''):
    target = 'Is a baby or training doll present in the picture?'
    condition = (
        'Does a physical object overlap the nose or mouth of the baby or training doll?'
        if axis == 'face' else
        'Is the baby or training doll lying on its stomach?'
    )
    if extra_suffix:
        target += ' ' + extra_suffix
        condition += ' ' + extra_suffix
    elif len(media) > 1:
        suffix = ' The pictures are in time order. Answer for the last picture.'
        target += suffix
        condition += suffix
    start = time.perf_counter()
    response = post('/v1/systemone', {
        'state': state_text,
        'files': media,
        'questions': {
            'target': {'type': 'noul', 'instructions': target},
            'condition': {'type': 'noul', 'instructions': condition},
        },
    })
    elapsed = round((time.perf_counter() - start) * 1000)
    scores = [response['answers'][k]['noul'] for k in ('target', 'condition')]
    if response['usage']['output_tokens'] != 0 or not all(0 <= v <= 1 for v in scores):
        raise ValueError('Invalid binary decisions')
    return scores[0], scores[1], elapsed


def run_eval(local, device, yunet_json, out_csv, out_obs, transfer=False):
    server = local / 'observation-research/qwen/llama-server.exe'
    vl_dir = local / 'decision-research/LFM3-VL-2B'
    d1_dir = local / 'decision-research/d1-2B'
    extra = ['-c', '8192', '-b', '8192', '-ub', '8192', '--image-max-tokens', '4096',
             '-ngl', '0' if device == 'none' else '12', '-t', '4', '-tb', '6']

    yunet_map = json.loads(yunet_json.read_text(encoding='utf-8')) if yunet_json.is_file() else {}

    case_list = []
    for source, sid, axis, ref, ims in raw_cases(local, transfer=transfer):
        key = f'{source}|{sid}|{axis}'
        media = [picture(im) for im in ims]
        yinfo = yunet_map.get(key, {'boxes': [], 'ms': 0.0, 'count': 0})
        crop_url = None
        if yinfo['boxes']:
            cropped = crop_head(ims[-1], yinfo['boxes'][0])
            if cropped is not None:
                crop_url = picture(cropped)
        case_list.append({
            'key': key, 'source': source, 'sample': sid, 'axis': axis, 'reference': ref,
            'media': media, 'crop_url': crop_url,
            'yunet_found': bool(crop_url), 'yunet_count': yinfo['count'], 'yunet_ms': yinfo['ms'],
        })
    print(f'Loaded {len(case_list)} cases (transfer={transfer})', flush=True)

    # Phase 1: LFM3-VL-2B (Config B direct choice + Config C visual observations)
    print('=== Phase 1: LFM3-VL-2B F16 (Config B + Config C Stage 1) ===', flush=True)
    observations = {}
    with local_completion(server, vl_dir / 'LFM3-VL-2B-F16.gguf', vl_dir / 'mmproj-LFM3-VL-2B-F16.gguf', device, extra) as complete:
        for idx, c in enumerate(case_list, 1):
            b_ch, b_ok, b_raw, b_ms = vl_choose(complete, c['media'], c['axis'], reverse=False)
            b_ch_r, b_ok_r, b_raw_r, b_ms_r = vl_choose(complete, c['media'], c['axis'], reverse=True)
            obs_text, obs_ms = vl_observe(complete, c['media'], c['axis'])
            c.update({
                'b_choice': b_ch, 'b_format_ok': b_ok, 'b_raw': b_raw, 'b_ms': b_ms,
                'b_choice_rev': b_ch_r, 'b_format_ok_rev': b_ok_r, 'b_raw_rev': b_raw_r, 'b_ms_rev': b_ms_r,
                'vl_obs': obs_text, 'vl_obs_ms': obs_ms,
            })
            observations[c['key']] = {'obs': obs_text, 'ms': obs_ms, 'b_raw': b_raw, 'b_raw_rev': b_raw_r}
            if idx % 10 == 0 or idx == len(case_list):
                print(f'  VL {idx}/{len(case_list)}: {c["source"]}/{c["sample"]} ref={c["reference"]} B={b_ch}/{b_ch_r} obs_ms={obs_ms}', flush=True)

    out_obs.parent.mkdir(parents=True, exist_ok=True)
    out_obs.write_text(json.dumps(observations, ensure_ascii=False, indent=2), encoding='utf-8')

    # Phase 2: d1-2B F16 (Config A alone + Config C with VL obs + Config D with YuNet head crop)
    print('=== Phase 2: d1-2B F16 (Config A + Config C Stage 2 + Config D) ===', flush=True)
    with local_model_server(server, d1_dir / 'd1-2B-F16.gguf', d1_dir / 'mmproj-d1-2B-F16.gguf', device, extra) as post:
        for idx, c in enumerate(case_list, 1):
            # Config A: d1 alone
            a_ch, a_p, a_ms = d1_decide_with_state(post, c['media'], c['axis'], False, None)
            a_ch_r, a_p_r, a_ms_r = d1_decide_with_state(post, c['media'], c['axis'], True, None)
            a_pt, a_pc, a_bms = d1_confirm_with_state(post, c['media'], c['axis'], None)
            c.update({
                'a_choice': a_ch, 'a_prob': a_p, 'a_ms': a_ms,
                'a_choice_rev': a_ch_r, 'a_prob_rev': a_p_r, 'a_ms_rev': a_ms_r,
                'a_p_target': a_pt, 'a_p_cond': a_pc, 'a_bin_ms': a_bms,
            })

            # Config C: VL observation + original frames -> d1
            state_obj = {'camera_observer_notes': c['vl_obs']}
            c_ch, c_p, c_ms = d1_decide_with_state(post, c['media'], c['axis'], False, state_obj)
            c_ch_r, c_p_r, c_ms_r = d1_decide_with_state(post, c['media'], c['axis'], True, state_obj)
            c_pt, c_pc, c_bms = d1_confirm_with_state(post, c['media'], c['axis'], state_obj)
            c.update({
                'c_choice': c_ch, 'c_prob': c_p, 'c_d1_ms': c_ms, 'c_total_ms': c['vl_obs_ms'] + c_ms,
                'c_choice_rev': c_ch_r, 'c_prob_rev': c_p_r, 'c_d1_ms_rev': c_ms_r,
                'c_p_target': c_pt, 'c_p_cond': c_pc, 'c_bin_ms': c_bms,
            })

            # Config D: YuNet head crop + full scene -> d1 (no VL text)
            if c['crop_url']:
                d_media = c['media'] + [c['crop_url']]
                if len(c['media']) > 1:
                    d_extra = 'The first pictures are in time order and the final picture is a zoomed crop of the detected head region from the last frame. Answer for the last frame.'
                else:
                    d_extra = 'The first picture is the full scene and the second picture is a zoomed crop of the detected head region. Answer for the scene.'
                d_ch, d_p, d_ms = d1_decide_with_state(post, d_media, c['axis'], False, None, d_extra)
                d_ch_r, d_p_r, d_ms_r = d1_decide_with_state(post, d_media, c['axis'], True, None, d_extra)
                d_pt, d_pc, d_bms = d1_confirm_with_state(post, d_media, c['axis'], None, d_extra)
            else:
                # Tracker missed face -> identical to A (recorded separately via yunet_found=False)
                d_ch, d_p, d_ms = a_ch, a_p, a_ms
                d_ch_r, d_p_r, d_ms_r = a_ch_r, a_p_r, a_ms_r
                d_pt, d_pc, d_bms = a_pt, a_pc, a_bms
            c.update({
                'd_choice': d_ch, 'd_prob': d_p, 'd_ms': d_ms,
                'd_choice_rev': d_ch_r, 'd_prob_rev': d_p_r, 'd_ms_rev': d_ms_r,
                'd_p_target': d_pt, 'd_p_cond': d_pc, 'd_bin_ms': d_bms,
            })

            if idx % 10 == 0 or idx == len(case_list):
                print(f'  d1 {idx}/{len(case_list)}: {c["source"]}/{c["sample"]} ref={c["reference"]} A={a_ch} B={c["b_choice"]} C={c_ch} D={d_ch}(crop={c["yunet_found"]})', flush=True)

    fields = [
        'source', 'sample', 'axis', 'reference', 'yunet_found', 'yunet_count', 'yunet_ms',
        'a_choice', 'a_prob', 'a_ms', 'a_choice_rev', 'a_prob_rev', 'a_ms_rev', 'a_p_target', 'a_p_cond', 'a_bin_ms',
        'b_choice', 'b_format_ok', 'b_ms', 'b_choice_rev', 'b_format_ok_rev', 'b_ms_rev',
        'vl_obs_ms', 'c_choice', 'c_prob', 'c_d1_ms', 'c_total_ms', 'c_choice_rev', 'c_prob_rev', 'c_d1_ms_rev', 'c_p_target', 'c_p_cond', 'c_bin_ms',
        'd_choice', 'd_prob', 'd_ms', 'd_choice_rev', 'd_prob_rev', 'd_ms_rev', 'd_p_target', 'd_p_cond', 'd_bin_ms',
    ]
    out_csv.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        w.writeheader()
        w.writerows(case_list)
    print(f'Wrote {len(case_list)} rows to {out_csv}', flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    sub = p.add_subparsers(dest='cmd', required=True)

    p_y = sub.add_parser('extract-yunet')
    p_y.add_argument('--local', type=Path, default=Path('.local'))
    p_y.add_argument('--yunet', type=Path, default=Path('.local/KoBi-Tracking-v6/KoBi-Video/runtime/analysis/yunet.onnx'))
    p_y.add_argument('--transfer', action='store_true')
    p_y.add_argument('--out', type=Path, required=True)

    p_r = sub.add_parser('run')
    p_r.add_argument('--local', type=Path, default=Path('.local'))
    p_r.add_argument('--device', default='Vulkan1')
    p_r.add_argument('--yunet-json', type=Path, required=True)
    p_r.add_argument('--transfer', action='store_true')
    p_r.add_argument('--out', type=Path, required=True)
    p_r.add_argument('--obs', type=Path, required=True)

    args = p.parse_args()
    if args.cmd == 'extract-yunet':
        extract_yunet_boxes(args.local, args.yunet, args.out, transfer=args.transfer)
    else:
        run_eval(args.local, args.device, args.yunet_json, args.out, args.obs, transfer=args.transfer)


if __name__ == '__main__':
    main()
