"""Two-second BEATs CPU scorer for PCM16, with the published Kaldi front end."""
import hashlib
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
