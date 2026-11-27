"""Evaluate MIT-licensed ta012/SSLAM_AS2M_Finetuned against KoBi's noisy DEMAND room benchmark
and ESC-50 replication negatives, using identical 2s causal windows (and clip-level reference)."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import time
import wave
import zipfile

import av
import importlib.util
import kaldi_native_fbank as knf
import numpy as np
from safetensors.torch import load_file as load_safetensors
import sys
import types
import torch

ROOMS = {'DKITCHEN': '7ffbf52d7f4699f96927846103dc8788', 'DLIVING': '46741384d9e434a0bd8b3ec1830b6052'}
# AudioSet-2M indices from SSLAM README: 22=Crying, sobbing; 23=Baby cry, infant cry; 24=Whimper
CRY_INDICES = [22, 23, 24]
BABY_CRY_ONLY = 23


def load_room(folder, name):
    archive = folder / (name + '_16k.zip')
    if hashlib.md5(archive.read_bytes()).hexdigest() != ROOMS[name]:
        raise ValueError('Unexpected DEMAND archive: ' + name)
    with zipfile.ZipFile(archive) as src:
        path, = [p for p in src.namelist() if p.lower().endswith('/ch01.wav')]
        with wave.open(io.BytesIO(src.read(path))) as wav:
            assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (16000, 1, 2)
            return np.frombuffer(wav.readframes(wav.getnframes()), '<i2').astype(np.float32)


def decode_16k_f32(path):
    resampler = av.AudioResampler(format='s16', layout='mono', rate=16000)
    chunks = []
    with av.open(str(path)) as container:
        for frame in container.decode(audio=0):
            for out in resampler.resample(frame):
                chunks.append(out.to_ndarray().reshape(-1))
        for out in resampler.resample(None):
            chunks.append(out.to_ndarray().reshape(-1))
    return np.concatenate(chunks).astype(np.float32)


def mix_at_snr(voice, noise, snr):
    ratio = np.linalg.norm(voice) / max(np.linalg.norm(noise), 1e-6)
    mixed = voice + noise * ratio * 10 ** (-snr / 20)
    return mixed * min(1.0, 32767.0 / max(1.0, np.max(np.abs(mixed))))


def kaldi_fbank_sslam(wave_f32, target_frames):
    # Match torchaudio.compliance.kaldi.fbank(htk_compat=True, sample_frequency=16000,
    # use_energy=False, window_type='hanning', num_mel_bins=128, dither=0.0, frame_shift=10)
    w = (wave_f32 / 32768.0).astype(np.float32)
    w = w - float(w.mean())
    opts = knf.FbankOptions()
    opts.frame_opts.samp_freq = 16000
    opts.frame_opts.frame_shift_ms = 10.0
    opts.frame_opts.frame_length_ms = 25.0
    opts.frame_opts.dither = 0.0
    opts.frame_opts.window_type = 'hanning'
    opts.frame_opts.snip_edges = True
    opts.mel_opts.num_bins = 128
    opts.mel_opts.low_freq = 20.0
    opts.mel_opts.high_freq = 0.0
    opts.htk_compat = True
    opts.use_energy = False
    fb = knf.OnlineFbank(opts)
    fb.accept_waveform(16000, w.tolist())
    fb.input_finished()
    n = fb.num_frames_ready
    feats = np.stack([fb.get_frame(i) for i in range(n)], axis=0) if n > 0 else np.zeros((1, 128), np.float32)
    if feats.shape[0] < target_frames:
        pad = np.zeros((target_frames - feats.shape[0], 128), dtype=np.float32)
        feats = np.concatenate([feats, pad], axis=0)
    else:
        feats = feats[:target_frames]
    feats = (feats - (-4.268)) / (4.569 * 2.0)
    return torch.from_numpy(feats[None, None, :, :])


def load_eat_direct(model_dir: Path):
    pkg_name = '_sslam_eat_pkg'
    pkg = types.ModuleType(pkg_name)
    pkg.__path__ = [str(model_dir)]
    sys.modules[pkg_name] = pkg
    for mod_name in ('configuration_eat', 'model_core', 'eat_model'):
        spec = importlib.util.spec_from_file_location(f'{pkg_name}.{mod_name}', model_dir / f'{mod_name}.py')
        mod = importlib.util.module_from_spec(spec)
        sys.modules[f'{pkg_name}.{mod_name}'] = mod
        spec.loader.exec_module(mod)
    cfg_dict = json.loads((model_dir / 'config.json').read_text(encoding='utf-8'))
    cfg = sys.modules[f'{pkg_name}.configuration_eat'].EATConfig(**cfg_dict)
    model = sys.modules[f'{pkg_name}.eat_model'].EAT(cfg)
    raw_sd = load_safetensors(str(model_dir / 'model.safetensors'))
    sd = {(k[6:] if k.startswith('model.') else k): v for k, v in raw_sd.items()}
    model.load_state_dict(sd, strict=True)
    return model.eval()


class SSLAMScorer:
    def __init__(self, model_dir, target_frames=208):
        torch.set_num_threads(4)
        self.model = load_eat_direct(model_dir)
        self.target_frames = target_frames

    def score_batch(self, waves):
        batch = torch.cat([kaldi_fbank_sslam(w, self.target_frames) for w in waves], dim=0)
        with torch.inference_mode():
            probs = torch.sigmoid(self.model(batch)).numpy()
        return probs[:, CRY_INDICES].max(axis=1), probs[:, BABY_CRY_ONLY]


def sliding_windows(x, win=32000, hop=7680):
    if len(x) < win:
        return [np.pad(x, (0, win - len(x)))]
    return [x[j:j + win] for j in range(0, len(x) - win + 1, hop)]


def sustained_hit(scores, thr):
    recent = []
    for s in scores:
        recent = (recent + [s >= thr])[-3:]
        if sum(recent) >= 2:
            return True
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--infant-research', type=Path, default=Path('.local/infant-research'))
    ap.add_argument('--model-dir', type=Path, default=Path('.local/infant-research/sslam-as2m'))
    ap.add_argument('--out', type=Path, required=True)
    args = ap.parse_args()

    scorer = SSLAMScorer(args.model_dir, target_frames=208)  # 2.08s causal window (13x8 patches)
    rooms = {name: load_room(args.infant_research, name) for name in ROOMS}
    pos = [r for r in json.loads((args.infant_research / 'corpus/manifest.json').read_text()) if r['cohort'] == 'donate']

    # 1. Latency benchmark on 10 single 2s windows
    lat = []
    dummy = rooms['DKITCHEN'][:32000]
    scorer.score_batch([dummy])  # warmup
    for _ in range(10):
        t0 = time.perf_counter()
        scorer.score_batch([dummy])
        lat.append((time.perf_counter() - t0) * 1000)
    lat.sort()
    print(f'SSLAM 2s causal window latency (CPU 4 threads, n=10): median={lat[5]:.1f} ms, range={lat[0]:.1f}-{lat[-1]:.1f} ms', flush=True)

    # 2. 10 minutes continuous DEMAND room audio (step 1.0s = 600 windows -> batch size 16 for speed, exact causal 2s windows)
    room_max_3, room_max_baby = {}, {}
    room_scores_3, room_scores_baby = {}, {}
    for name, data in rooms.items():
        wins = sliding_windows(data, win=32000, hop=16000)  # 1s stride across 5 min = ~299 windows
        s3, sb = [], []
        for i in range(0, len(wins), 16):
            p3, pb = scorer.score_batch(wins[i:i + 16])
            s3.extend(p3.tolist())
            sb.extend(pb.tolist())
        room_scores_3[name] = s3
        room_scores_baby[name] = sb
        room_max_3[name] = max(s3)
        room_max_baby[name] = max(sb)
        print(f'DEMAND {name} (5 min, {len(wins)} 2s-windows): max(3-class)={max(s3):.4f}, max(baby_cry)={max(sb):.4f}', flush=True)

    # 3. 60 Donate-a-cry files at Clean, +10 dB, 0 dB, -5 dB
    room_list = [rooms['DKITCHEN'], rooms['DLIVING']]
    clip_results = {cond: {'s3': [], 'sb': []} for cond in ['clean', '10', '0', '-5']}
    for idx, row in enumerate(pos):
        voice = decode_16k_f32(args.infant_research / 'corpus' / row['file'])
        room = room_list[idx % 2]
        start = int(row['sha256'][:8], 16) % (len(room) - len(voice) + 1)
        noise = room[start:start + len(voice)]
        for cond, snr in [('clean', None), ('10', 10), ('0', 0), ('-5', -5)]:
            sig = voice if snr is None else mix_at_snr(voice, noise, snr)
            wins = sliding_windows(sig, win=32000, hop=7680)
            p3, pb = scorer.score_batch(wins)
            clip_results[cond]['s3'].append(p3.tolist())
            clip_results[cond]['sb'].append(pb.tolist())
        if (idx + 1) % 15 == 0 or idx + 1 == len(pos):
            print(f'  Scored {idx+1}/{len(pos)} Donate-a-cry files across 4 SNRs...', flush=True)

    # 4. ESC-50 replication negative controls (184 files)
    rep_manifest = args.infant_research / 'replication/manifest.json'
    esc_neg_3, esc_neg_b = [], []
    if rep_manifest.exists():
        negs = [r for r in json.loads(rep_manifest.read_text()) if not r.get('positive', r.get('label'))]
        for idx, row in enumerate(negs):
            sig = decode_16k_f32(args.infant_research / 'replication' / row['file'])
            wins = sliding_windows(sig, win=32000, hop=7680)
            p3, pb = scorer.score_batch(wins)
            esc_neg_3.append(p3.tolist())
            esc_neg_b.append(pb.tolist())
            if (idx + 1) % 60 == 0 or idx + 1 == len(negs):
                print(f'  Scored {idx+1}/{len(negs)} ESC-50 replication controls...', flush=True)

    summary = {'latency_ms': lat, 'room_max_3': room_max_3, 'room_max_baby': room_max_baby, 'thresholds': []}
    print('\n=== SSLAM 2s CAUSAL THRESHOLD SWEEP (2/3 sustained windows) ===')
    for mode_name, key, rm_scores, neg_list in [
        ('3-class (cry/sob/whimper)', 's3', room_scores_3, esc_neg_3),
        ('baby_cry_only (idx 23)', 'sb', room_scores_baby, esc_neg_b),
    ]:
        print(f'\nMode: {mode_name}')
        for thr in (0.10, 0.15, 0.20, 0.24, 0.30, 0.40):
            rm_fp = sum(1 for nm in ROOMS if sustained_hit(rm_scores[nm], thr))
            esc_fp = sum(1 for sc in neg_list if sustained_hit(sc, thr))
            hits = {c: sum(1 for sc in clip_results[c][key] if sustained_hit(sc, thr)) for c in ('clean', '10', '0', '-5')}
            line = (f'  thr={thr:.2f} | DEMAND_FP={rm_fp}/2 rooms | ESC184_FP={esc_fp}/{len(neg_list)} | '
                    f'clean={hits["clean"]}/60 | +10dB={hits["10"]}/60 | 0dB={hits["0"]}/60 | -5dB={hits["-5"]}/60')
            print(line)
            summary['thresholds'].append({'mode': mode_name, 'thr': thr, 'demand_fp': rm_fp, 'esc_fp': esc_fp, 'hits': hits})

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(f'\nSaved summary -> {args.out}')


if __name__ == '__main__':
    main()
