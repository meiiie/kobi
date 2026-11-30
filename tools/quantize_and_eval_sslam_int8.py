"""Compress MIT-licensed SSLAM_AS2M_Finetuned OpenVINO FP16 IR to INT8_SYM (~86 MB)
with zero test-set leakage, verify numerical parity & idle CPU latency, and run the full
KoBi benchmark suite (DEMAND 10 min, 60 Donate-a-cry @ 4 SNRs, 184 ESC-50, 41 real videos)."""
import csv
import hashlib
import io
import json
from pathlib import Path
import time
import wave
import zipfile

import av
import kaldi_native_fbank as knf
import nncf
import numpy as np
import openvino as ov

ROOT = Path(__file__).resolve().parents[1]
ROOMS = {'DKITCHEN': '7ffbf52d7f4699f96927846103dc8788', 'DLIVING': '46741384d9e434a0bd8b3ec1830b6052'}


def load_room(folder, name):
    archive = folder / (name + '_16k.zip')
    if hashlib.md5(archive.read_bytes()).hexdigest() != ROOMS[name]:
        raise ValueError('Unexpected DEMAND archive: ' + name)
    with zipfile.ZipFile(archive) as src:
        path, = [p for p in src.namelist() if p.lower().endswith('/ch01.wav')]
        with wave.open(io.BytesIO(src.read(path))) as wav:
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


def make_fbank_opts():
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
    return opts


FBANK_OPTS = make_fbank_opts()


def kaldi_fbank_sslam(wave_f32, target_frames=208):
    w = (wave_f32 / 32768.0).astype(np.float32)
    w = w - float(w.mean())
    fb = knf.OnlineFbank(FBANK_OPTS)
    fb.accept_waveform(16000, w.tolist())
    fb.input_finished()
    n = fb.num_frames_ready
    feats = np.stack([fb.get_frame(i) for i in range(n)], axis=0) if n > 0 else np.zeros((1, 128), np.float32)
    if feats.shape[0] < target_frames:
        feats = np.concatenate([feats, np.zeros((target_frames - feats.shape[0], 128), np.float32)], axis=0)
    else:
        feats = feats[:target_frames]
    feats = (feats - (-4.268)) / (4.569 * 2.0)
    return feats[None, None, :, :].astype(np.float32)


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


def compress_int8(fp16_xml, int8_xml):
    print('Reading FP16 IR and applying NNCF INT8_SYM weight compression...', flush=True)
    ov_model = ov.Core().read_model(str(fp16_xml))
    compressed = nncf.compress_weights(ov_model, mode=nncf.CompressWeightsMode.INT8_SYM)
    ov.save_model(compressed, str(int8_xml), compress_to_fp16=True)


def main():
    ov_dir = ROOT / '.local/infant-research/sslam-ov'
    fp16_xml = ov_dir / 'sslam-babycry-2s.xml'
    int8_xml = ov_dir / 'sslam-babycry-2s-int8.xml'
    int8_bin = ov_dir / 'sslam-babycry-2s-int8.bin'

    compress_int8(fp16_xml, int8_xml)
    core = ov.Core()
    xml_sha = hashlib.sha256(int8_xml.read_bytes()).hexdigest()
    bin_sha = hashlib.sha256(int8_bin.read_bytes()).hexdigest()
    bin_mb = int8_bin.stat().st_size / 1e6
    print(f'Saved INT8 IR: xml={int8_xml.stat().st_size/1e3:.1f} KB ({xml_sha[:12]}), bin={bin_mb:.2f} MB ({bin_sha[:12]})', flush=True)

    # Compile both FP16 and INT8 on CPU 4 threads for apples-to-apples latency & parity
    c_fp16 = core.compile_model(str(fp16_xml), 'CPU', {'INFERENCE_NUM_THREADS': 4})
    c_int8 = core.compile_model(str(int8_xml), 'CPU', {'INFERENCE_NUM_THREADS': 4})
    r_fp16 = c_fp16.create_infer_request()
    r_int8 = c_int8.create_infer_request()

    refs = np.load(ov_dir / 'parity_refs.npz')
    xs, ys_pt = refs['inputs'], refs['scores']
    ys_int8 = np.array([float(c_int8(xs[i:i + 1])[0].item()) for i in range(len(xs))], dtype=np.float32)
    max_diff = float(np.max(np.abs(ys_pt - ys_int8)))
    print(f'INT8 parity vs PyTorch FP32 (n={len(xs)}): max_abs_diff={max_diff:.6f}', flush=True)

    # Idle latency benchmark (n=20)
    sample = xs[0:1]
    lat = {}
    for name, req in (('fp16', r_fp16), ('int8', r_int8)):
        req.infer({0: sample})
        ts = []
        for _ in range(20):
            t0 = time.perf_counter()
            req.infer({0: sample})
            ts.append((time.perf_counter() - t0) * 1000.0)
        lat[name] = [round(float(x), 1) for x in np.percentile(ts, [50, 95])]
        print(f'Idle CPU latency {name.upper()} (4 threads, n=20): median={lat[name][0]} ms, p95={lat[name][1]} ms', flush=True)

    def score_waves(waves):
        out = []
        for w in waves:
            r_int8.infer({0: kaldi_fbank_sslam(w)})
            out.append(float(r_int8.get_output_tensor().data.item()))
        return out

    # 1. DEMAND 10 min (1s hop)
    inf_dir = ROOT / '.local/infant-research'
    rooms = {name: load_room(inf_dir, name) for name in ROOMS}
    room_scores = {}
    for name, data in rooms.items():
        wins = sliding_windows(data, win=32000, hop=16000)
        sc = score_waves(wins)
        room_scores[name] = sc
        print(f'INT8 DEMAND {name} (5 min, {len(wins)} wins): max={max(sc):.4f}', flush=True)

    # 2. 60 Donate-a-cry @ Clean / +10 / 0 / -5 dB
    pos = [r for r in json.loads((inf_dir / 'corpus/manifest.json').read_text()) if r['cohort'] == 'donate']
    room_list = [rooms['DKITCHEN'], rooms['DLIVING']]
    donate_scores = {c: [] for c in ('clean', '10', '0', '-5')}
    for idx, row in enumerate(pos):
        voice = decode_16k_f32(inf_dir / 'corpus' / row['file'])
        room = room_list[idx % 2]
        start = int(row['sha256'][:8], 16) % (len(room) - len(voice) + 1)
        noise = room[start:start + len(voice)]
        for cond, snr in (('clean', None), ('10', 10), ('0', 0), ('-5', -5)):
            sig = voice if snr is None else mix_at_snr(voice, noise, snr)
            donate_scores[cond].append(score_waves(sliding_windows(sig, win=32000, hop=7680)))
        if (idx + 1) % 20 == 0 or idx + 1 == len(pos):
            print(f'  INT8 Donate-a-cry: {idx+1}/{len(pos)}...', flush=True)

    # 3. 184 ESC-50 replication negative controls
    negs = [r for r in json.loads((inf_dir / 'replication/manifest.json').read_text()) if not r.get('positive', r.get('label'))]
    esc_scores = []
    for idx, row in enumerate(negs):
        sig = decode_16k_f32(inf_dir / 'replication' / row['file'])
        esc_scores.append(score_waves(sliding_windows(sig, win=32000, hop=7680)))
        if (idx + 1) % 60 == 0 or idx + 1 == len(negs):
            print(f'  INT8 ESC-50: {idx+1}/{len(negs)}...', flush=True)

    # 4. 41 real videos (SHA-256 verified)
    sha_map = {}
    for vd in (ROOT / '.local/ave-replay/clips', ROOT / '.local/plos-replay/clips', ROOT / '.local/commons-replay/clips'):
        if vd.is_dir():
            for f in sorted(vd.iterdir()):
                if f.is_file():
                    sha_map[hashlib.sha256(f.read_bytes()).hexdigest()] = f
    real_rows = []
    with (ROOT / 'docs/real-video-results.csv').open(encoding='utf-8-sig', newline='') as f:
        for row in csv.DictReader(f):
            wav = decode_16k_f32(sha_map[row['media_sha256']])
            sc = score_waves(sliding_windows(wav, win=32000, hop=7680))
            is_cry = ('cry' in row['source_label'].lower()) or ('khóc' in row['source_label'].lower())
            real_rows.append({'corpus': row['corpus'], 'video_id': row['video_id'], 'label': row['source_label'], 'is_cry': is_cry, 'scores': sc, 'max': round(max(sc), 4)})
    print(f'  INT8 41 real videos scored.', flush=True)

    sweep = []
    print('\n=== SSLAM INT8 (baby_cry_only idx 23) THRESHOLD SWEEP ===')
    for thr in (0.08, 0.10, 0.12, 0.15):
        rm_fp = sum(1 for nm in ROOMS if sustained_hit(room_scores[nm], thr))
        esc_fp = sum(1 for sc in esc_scores if sustained_hit(sc, thr))
        hits = {c: sum(1 for sc in donate_scores[c] if sustained_hit(sc, thr)) for c in ('clean', '10', '0', '-5')}
        ave_cry = sum(1 for r in real_rows if r['corpus'] == 'ave' and r['is_cry'] and sustained_hit(r['scores'], thr))
        ave_neg = sum(1 for r in real_rows if r['corpus'] == 'ave' and not r['is_cry'] and sustained_hit(r['scores'], thr))
        com_cry = sum(1 for r in real_rows if r['corpus'] == 'commons' and r['is_cry'] and sustained_hit(r['scores'], thr))
        plos_cry = sum(1 for r in real_rows if r['corpus'] == 'plos' and r['is_cry'] and sustained_hit(r['scores'], thr))
        rec = {'thr': thr, 'demand_fp': rm_fp, 'esc_fp': esc_fp, 'donate': hits, 'ave_cry': ave_cry, 'ave_neg_fp': ave_neg, 'com_cry': com_cry, 'plos_cry': plos_cry}
        sweep.append(rec)
        print(f"  thr={thr:.2f} | DEMAND_FP={rm_fp}/2 | ESC184_FP={esc_fp}/184 | AVE_neg_FP={ave_neg}/18 | "
              f"clean={hits['clean']}/60 +10dB={hits['10']}/60 0dB={hits['0']}/60 -5dB={hits['-5']}/60 | "
              f"AVE_cry={ave_cry}/16 Com={com_cry}/1 PLOS={plos_cry}/1", flush=True)

    summary = {
        'xml_sha256': xml_sha,
        'bin_sha256': bin_sha,
        'bin_mb': round(bin_mb, 2),
        'max_abs_diff_vs_fp32': max_diff,
        'idle_latency_p50_p95_ms': lat,
        'demand_max': {k: round(max(v), 4) for k, v in room_scores.items()},
        'sweep': sweep,
    }
    out = ROOT / 'docs/model-results-2026-11-27/sslam-int8-results.json'
    out.write_text(json.dumps(summary, indent=2), encoding='utf-8')
    print(f'\nSaved -> {out}')


if __name__ == '__main__':
    main()
