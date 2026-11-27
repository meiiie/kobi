"""Paired, local 16 kHz evaluation of NVIDIA RE-USE upstream of KoBi's frozen cry gates."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import time
import wave

import numpy as np

RATE = 16000
WEIGHTS = '06badaf4029b297f97f7fe48d62990b48d5482608210df577354e0d4e0ed70e1'


def save_audio(path, samples):
    with wave.open(str(path), 'wb') as file:
        file.setparams((1, 2, RATE, 0, 'NONE', 'not compressed'))
        file.writeframes(np.rint(samples).clip(-32768, 32767).astype('<i2').tobytes())


def load_audio(path):
    with wave.open(str(path), 'rb') as file:
        assert (file.getframerate(), file.getsampwidth(), file.getnchannels()) == (RATE, 2, 1)
        return np.frombuffer(file.readframes(file.getnframes()), '<i2')


def prepare(out, research):
    import imageio_ffmpeg
    from evaluate_room_audio import ROOMS, load_room, mix_at_snr
    raw = out/'raw'
    raw.mkdir(parents=True, exist_ok=True)
    rooms = [load_room(research, name) for name in ROOMS]
    corpus = research/'corpus'
    rows = json.loads((corpus/'manifest.json').read_text())
    manifest = {}

    def decode(row):
        path = corpus/row['file']
        if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError(f'Changed corpus file: {path.name}')
        data = subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin','-v','error',
            '-i',str(path),'-ac','1','-ar',str(RATE),'-f','s16le','-'])
        return np.frombuffer(data, '<i2').astype(np.float32)

    def entry(name, group, source, samples):
        save_audio(raw/(name+'.wav'), samples)
        manifest[name] = {'group':group, 'source':source, 'samples':len(samples)}

    for i, row in enumerate(r for r in rows if r['cohort'] == 'donate'):
        voice = decode(row)
        room = rooms[i % len(rooms)]
        start = int(row['sha256'][:8], 16) % (len(room)-len(voice)+1)
        entry(f'cry-{i:02}', 'cry-0dB', row['sha256'],
              mix_at_snr(voice, room[start:start+len(voice)], 0))
    for name, room in zip(ROOMS, rooms):
        for i in range(10):
            start = i*30*RATE
            entry(f'{name}-{i:02}', 'room', name, room[start:start+5*RATE])
    cats = {'cat','dog','laughing','coughing','sneezing'}
    for row in rows:
        if row['fold'] in (4,5) and row['category'] in cats and row['label'] == 0:
            entry('esc-'+row['sha256'][:12], 'esc-control', row['category'], decode(row))
    counts = [sum(v['group']==g for v in manifest.values()) for g in ('cry-0dB','room','esc-control')]
    if counts != [60,20,20]:
        raise ValueError(f'Unexpected dataset: {counts}')
    (out/'manifest.json').write_text(json.dumps(manifest, indent=1))
    print('Prepared', counts, flush=True)


def enhance(out, upstream):
    import torch
    from safetensors.torch import load_file
    sys.path.insert(0, str(upstream.resolve()))
    from models.generator_SEMamba_time_d4 import SEMamba
    from models.stfts import mag_phase_stft, mag_phase_istft
    from utils.util import pad_or_trim_to_match

    weights = upstream/'model.safetensors'
    if hashlib.sha256(weights.read_bytes()).hexdigest() != WEIGHTS:
        raise ValueError('Unexpected NVIDIA release')
    cfg = json.loads((upstream/'config.json').read_text())
    model = SEMamba(cfg)
    model.load_state_dict(load_file(str(weights)), strict=True)
    model.eval().cuda()
    stft = cfg['stft_cfg']
    fft, hop, win = [stft[k]*RATE//stft['sampling_rate'] for k in ('n_fft','hop_size','win_size')]
    comp = cfg['model_cfg']['compress_factor']
    dest = out/'enhanced'
    dest.mkdir(exist_ok=True)
    manifest = json.loads((out/'manifest.json').read_text())
    times = {}
    with torch.inference_mode():
        for i, name in enumerate(manifest):
            raw = load_audio(out/'raw'/(name+'.wav')).astype(np.float32)/32768
            torch.cuda.synchronize()
            start = time.perf_counter()
            x = torch.from_numpy(raw[None]).cuda()
            mag, pha, _ = mag_phase_stft(x, fft, hop, win, comp)
            mag, pha, _ = model(mag, pha)
            zeros = (torch.expm1(torch.relu(mag)) == 0).float().mean(dim=1)
            mag[:, :, zeros[0] > .5] = 0
            audio = mag_phase_istft(mag, pha, fft, hop, win, comp)
            audio = pad_or_trim_to_match(x, audio, pad_value=1e-8).cpu().numpy()[0]
            times[name] = time.perf_counter()-start
            if len(audio) != len(raw) or not np.isfinite(audio).all():
                raise ValueError(name)
            save_audio(dest/(name+'.wav'),audio*32768)
            if (i+1)%10 == 0 or i == 0:
                print(i+1, '/', len(manifest), 'last seconds', round(times[name],2), flush=True)
    (out/'timing.json').write_text(json.dumps(times))


def score(out, channel, yamnet, beats):
    from cry_yamnet import CryModel
    from cry_beats import BeatsCry
    from evaluate_room_audio import episodes, sustained_episodes
    early, sustained = CryModel(yamnet), BeatsCry(beats)
    result = {}
    manifest = json.loads((out/'manifest.json').read_text())
    for name, row in manifest.items():
        pcm = load_audio(out/channel/(name+'.wav'))
        if len(pcm) != row['samples']:
            raise ValueError(name)
        result[name] = [bool(episodes(pcm, early)), bool(sustained_episodes(pcm, sustained, stop_at_first=True))]
    (out/(channel+'-scores.json')).write_text(json.dumps(result))


def compare(out):
    manifest = json.loads((out/'manifest.json').read_text())
    before, after = [json.loads((out/(k+'-scores.json')).read_text()) for k in ('raw','enhanced')]
    times = json.loads((out/'timing.json').read_text())
    for group in ('cry-0dB','room','esc-control'):
        names = [k for k,r in manifest.items() if r['group']==group]
        for label,hit in [('journal',any),('sustained',lambda v:v[1])]:
            pairs = [(hit(before[k]),hit(after[k])) for k in names]
            both = sum(a and b for a,b in pairs)
            gained = sum(b and not a for a,b in pairs)
            lost = sum(a and not b for a,b in pairs)
            print(group,label,len(names),'before',both+lost,'after',both+gained,
                  'gained',gained,'lost',lost,'either',both+gained+lost)
    print('Enhancement seconds / input seconds:',sum(times.values()),'/',
          sum(r['samples'] for r in manifest.values())/RATE)
    speed = [t / (manifest[k]['samples']/RATE) for k,t in times.items()]
    print('Files slower than playback:',sum(r > 1 for r in speed),'/',len(speed),
          'median/p95 seconds per audio second:',np.percentile(speed,[50,95]))
    power = {}
    for channel in ('raw','enhanced'):
        power[channel] = sum(np.square(load_audio(out/channel/(k+'.wav')), dtype=np.float64).sum()
                             for k,r in manifest.items() if r['group']=='room')
    print('Room-only level change (aggregate RMS dB):',
          10*np.log10(power['enhanced']/power['raw']) if power['enhanced'] else '-inf')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('out', type=Path)
    sub = parser.add_subparsers(dest='action', required=True)
    sub.add_parser('prepare').add_argument('research', type=Path)
    sub.add_parser('enhance').add_argument('upstream', type=Path)
    scoring = sub.add_parser('score')
    scoring.add_argument('channel', choices=['raw','enhanced'])
    scoring.add_argument('yamnet', type=Path)
    scoring.add_argument('beats', type=Path)
    sub.add_parser('compare')
    args = parser.parse_args()
    if args.action == 'prepare':
        prepare(args.out, args.research)
    elif args.action == 'enhance':
        enhance(args.out, args.upstream)
    elif args.action == 'score':
        score(args.out, args.channel, args.yamnet, args.beats)
    else:
        compare(args.out)
