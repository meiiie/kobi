"""Replay continuous DEMAND room recordings and stress the frozen cry gate at fixed SNRs."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import wave
import zipfile

import imageio_ffmpeg
import numpy as np

from cry_corpus import fetch
from cry_yamnet import CryModel

ROOMS = {'DKITCHEN': '7ffbf52d7f4699f96927846103dc8788', 'DLIVING': '46741384d9e434a0bd8b3ec1830b6052'}


def load_room(folder, name):
    archive = folder / (name + '_16k.zip')
    if not archive.exists():
        archive.write_bytes(fetch('https://zenodo.org/records/1227121/files/' + archive.name + '?download=1'))
    if hashlib.md5(archive.read_bytes()).hexdigest() != ROOMS[name]:
        raise ValueError('Unexpected DEMAND archive')
    with zipfile.ZipFile(archive) as src:
        path, = [p for p in src.namelist() if p.lower().endswith('/ch01.wav')]
        with wave.open(io.BytesIO(src.read(path))) as wav:
            assert (wav.getframerate(), wav.getnchannels(), wav.getsampwidth()) == (16000, 1, 2)
            return np.frombuffer(wav.readframes(wav.getnframes()), '<i2').astype(np.float32)


def episodes(x, model):
    active, quiet, times = False, 0, []
    pcm = np.clip(np.rint(x), -32768, 32767).astype('<i2')
    for i in range(0, len(pcm)-15600+1, 7800):
        score = model.score(pcm[i:i+15600].tobytes())
        quiet = quiet + 1 if score <= .04 else 0
        if quiet >= 8:
            active = False
        if score >= .10 and not active:
            times.append((i+15600)/16000)
            active = True
    return times


def sustained_episodes(x, model, stop_at_first=False):
    pcm = np.rint(x).clip(-32768,32767).astype('<i2')
    recent, times = [], []
    active, quiet = False, 0
    for j in range(0, len(pcm)-32000+1, 7680):
        score = model.score(pcm[j:j+32000].tobytes())
        recent = (recent + [score >= .24])[-3:]
        quiet = quiet + 1 if score < .12 else 0
        if quiet >= 8:
            active = False
        if not active and sum(recent) >= 2:
            times.append((j+32000)/16000)
            active = True
            if stop_at_first:
                break
    return times


def mix_at_snr(voice, noise, snr):
    ratio = np.linalg.norm(voice) / max(np.linalg.norm(noise), 1e-6)
    mixed = voice + noise * ratio * 10**(-snr/20)
    return mixed * min(1., 32767 / max(1., np.max(np.abs(mixed))))


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder', type=Path)
    p.add_argument('model', type=Path)
    p.add_argument('--beats', type=Path)
    args = p.parse_args()
    model = CryModel(args.model)
    rooms = [load_room(args.folder, room) for room in ROOMS]
    pos = [r for r in json.loads((args.folder/'corpus/manifest.json').read_text()) if r['cohort']=='donate']
    strong = None
    if args.beats:
        from cry_beats import BeatsCry
        strong = BeatsCry(args.beats)
    for room, data in zip(ROOMS, rooms):
        print(room, 'seconds', len(data)/16000, 'early', episodes(data, model),
              'sustained', sustained_episodes(data, strong) if strong else None, flush=True)
    hits = {snr: np.zeros(3, dtype=int) for snr in [10, 0, -5]}
    for i, row in enumerate(pos):
        audio = subprocess.check_output([imageio_ffmpeg.get_ffmpeg_exe(), '-nostdin', '-v', 'error', '-i',
                         str(args.folder/'corpus'/row['file']), '-ac', '1', '-ar', '16000', '-f', 's16le', '-'])
        voice = np.frombuffer(audio, '<i2').astype(np.float32)
        room = rooms[i % len(rooms)]
        start = int(row['sha256'][:8], 16) % (len(room)-len(voice)+1)
        noise = room[start:start+len(voice)]
        for snr in hits:
            mixed = mix_at_snr(voice, noise, snr)
            early = bool(episodes(mixed, model))
            repeated = bool(strong and sustained_episodes(mixed, strong, stop_at_first=True))
            hits[snr] += [early, repeated, early or repeated]
    print('SNR dB: early, sustained (if enabled), either', hits, 'out of', len(pos))


if __name__ == '__main__':
    main()
