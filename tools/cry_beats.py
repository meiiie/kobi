"""Two-second BEATs CPU scorer for PCM16, with the published Kaldi front end."""
import hashlib
import json
from pathlib import Path

import kaldi_native_fbank as knf
import numpy as np
import openvino as ov

FILES = {'xml': '9a43a295f524d25b80b3671bbf343466e0385b090004f1df3df182fa58858408',
         'bin': '1b5903e3ce6157ea66ebe70769e3c08f453dce3a549ba05c153e7efec11cfc7e'}


class BeatsCry:
    def __init__(self, path):
        for ext, expected in FILES.items():
            if hashlib.sha256(Path(path).with_suffix('.' + ext).read_bytes()).hexdigest() != expected:
                raise ValueError('BEATs model checksum does not match')
        self.model = ov.Core().compile_model(str(path), 'CPU', {'INFERENCE_NUM_THREADS': 4})
        self.opts = knf.FbankOptions()
        self.opts.frame_opts.dither = 0
        self.opts.frame_opts.window_type = 'povey'
        self.opts.mel_opts.num_bins = 128

    def features(self, pcm):
        samples = np.frombuffer(pcm, '<i2').astype(np.float32)
        fb = knf.OnlineFbank(self.opts)
        fb.accept_waveform(16000, samples.tolist())
        bank = np.stack([fb.get_frame(i) for i in range(fb.num_frames_ready)])
        return (bank - 15.41663) / (2 * 6.55582)

    def score(self, pcm):
        if len(pcm) != 64000:
            raise ValueError('BEATs expects two seconds of PCM16.')
        return float(self.model(self.features(pcm)[None])[0].item())


SSLAM_FILES = {'xml': 'bfa3dc9253e207ab502c6e0059d2e03628ea9aa97f8e4980c55ffc8eaf42c766',
               'bin': 'ebac2824925d377f51abd0108a9f281df2ac81461ba9ec1f971eb0abdd22961b'}
LOCAL_SSLAM_NAME = 'sslam-babycry-2s-local-int8.xml'


def sha256(path):
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def sslam_hashes(path):
    return {ext: sha256(path.with_suffix('.' + ext)) for ext in SSLAM_FILES}


def verify_sslam(path):
    if path.name == 'sslam-babycry-2s-int8.xml':
        if sslam_hashes(path) != SSLAM_FILES:
            raise ValueError('SSLAM INT8 model checksum does not match')
    elif path.name == LOCAL_SSLAM_NAME:
        manifest = json.loads(path.with_suffix('.json').read_text(encoding='utf-8'))
        if sslam_hashes(path) != manifest:
            raise ValueError('Local SSLAM INT8 model checksum does not match')


class SslamCry:
    def __init__(self, path):
        verify_sslam(Path(path))
        self.model = ov.Core().compile_model(str(path), 'CPU', {'INFERENCE_NUM_THREADS': 4})
        self.opts = knf.FbankOptions()
        self.opts.frame_opts.dither = 0.0
        self.opts.frame_opts.samp_freq = 16000.0
        self.opts.frame_opts.frame_shift_ms = 10.0
        self.opts.frame_opts.frame_length_ms = 25.0
        self.opts.frame_opts.window_type = 'hanning'
        self.opts.frame_opts.snip_edges = True
        self.opts.mel_opts.num_bins = 128
        self.opts.mel_opts.low_freq = 20.0
        self.opts.mel_opts.high_freq = 0.0
        self.opts.htk_compat = True
        self.opts.use_energy = False

    def features(self, pcm):
        samples = np.frombuffer(pcm, '<i2').astype(np.float32) / 32768.0
        samples = samples - float(samples.mean())
        fb = knf.OnlineFbank(self.opts)
        fb.accept_waveform(16000.0, samples.tolist())
        out = np.zeros((208, 128), dtype=np.float32)
        ready = min(fb.num_frames_ready, 208)
        for i in range(ready):
            out[i] = fb.get_frame(i)
        return (out + 4.268) / (2.0 * 4.569)

    def score(self, pcm):
        if len(pcm) != 64000:
            raise ValueError('SSLAM expects two seconds of PCM16.')
        return float(self.model(self.features(pcm)[None, None])[0].item())
