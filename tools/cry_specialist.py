"""Pinned int8 DS-CNN cry specialist. Front end matches the YAMNet teacher."""
import hashlib
from pathlib import Path

import numpy as np
from ai_edge_litert.interpreter import Interpreter

STUDENT_HASH = 'cf7f879e2ae065f06ddc209830395bc1b448a5f819db44c7d40195095758f5ba'


class CrySpecialist:
    def __init__(self, path):
        if hashlib.sha256(Path(path).read_bytes()).hexdigest() != STUDENT_HASH:
            raise ValueError('Cry specialist checksum does not match.')
        self.model = Interpreter(model_path=str(path), num_threads=1)
        self.model.allocate_tensors()
        self.input = self.model.get_input_details()[0]
        self.output = self.model.get_output_details()[0]
        mel = lambda hz: 1127.0 * np.log1p(np.asarray(hz) / 700.0)
        bins = mel(np.linspace(0, 8000, 257))[:, None]
        edges = np.linspace(mel(125), mel(7500), 66)
        up = (bins - edges[:-2]) / (edges[1:-1] - edges[:-2])
        down = (edges[2:] - bins) / (edges[2:] - edges[1:-1])
        self.filters = np.maximum(0, np.minimum(up, down)).astype(np.float32)
        self.hann = np.hanning(401)[:-1].astype(np.float32)

    def score(self, pcm):
        wave = np.frombuffer(pcm, dtype='<i2').astype(np.float32) / 32768.0
        frames = np.lib.stride_tricks.sliding_window_view(wave, 400)[::160]
        magnitude = np.abs(np.fft.rfft(frames * self.hann, 512)).astype(np.float32)
        patches = np.log(magnitude @ self.filters + 0.001)
        scale, zero = self.input['quantization']
        x = np.clip(np.rint(patches / scale + zero), -128, 127).astype(np.int8)
        self.model.set_tensor(self.input['index'], x.reshape(self.input['shape']))
        self.model.invoke()
        scale, zero = self.output['quantization']
        logits = (self.model.get_tensor(self.output['index'])[0].astype(np.float32) - zero) * scale
        mass = np.exp(logits - logits.max())
        return float((mass[19] + mass[20]) / mass.sum())
