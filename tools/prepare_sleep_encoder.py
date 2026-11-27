"""Build a local FP32 RGB I3D encoder for KoBi's research video reader."""
import argparse
import hashlib
import importlib.util
from pathlib import Path

import numpy as np
import openvino as ov
import torch

from cry_corpus import fetch

REPO = 'https://raw.githubusercontent.com/v-iashin/video_features/5733fe7324faa772310f68b0c13d14dee482c72f/'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('folder', type=Path)
    folder = p.parse_args().folder
    folder.mkdir(parents=True, exist_ok=True)
    for source, sha in [
        ('models/i3d/i3d_src/i3d_net.py', 'f2f1c235146c79f33a3ee273540fe742dca7380b65a3333a481811f39c6dfacc'),
        ('models/i3d/checkpoints/i3d_rgb.pt', '9729d6f029170c682ffe8d57ddda2ead49cf232297db7b7bdec0fa316fe6764a')]:
        path = folder / Path(source).name
        data = path.read_bytes() if path.exists() else fetch(REPO + source)
        if hashlib.sha256(data).hexdigest() != sha:
            raise ValueError('Unexpected I3D asset: ' + path.name)
        if not path.exists():
            path.write_bytes(data)
    spec = importlib.util.spec_from_file_location('reference_i3d', folder / 'i3d_net.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    torch.set_num_threads(4)
    net = module.I3D(num_classes=400, modality='rgb')
    net.load_state_dict(torch.load(folder / 'i3d_rgb.pt', map_location='cpu', weights_only=True))

    class Encoder(torch.nn.Module):
        def __init__(self, model):
            super().__init__()
            self.model = model

        def forward(self, pixels):
            return self.model(pixels, features=True)

    model = Encoder(net).eval()
    sample = torch.rand(1, 3, 64, 224, 224, generator=torch.Generator().manual_seed(1)) * 2 - 1
    with torch.inference_mode():
        reference = model(sample).numpy()
        traced = torch.jit.trace(model, sample, check_trace=False)
    ir = ov.convert_model(traced, input=[tuple(sample.shape)])
    ov.save_model(ir, folder / 'i3d.xml', compress_to_fp16=False)
    compiled = ov.Core().compile_model(folder / 'i3d.xml', 'CPU', {'INFERENCE_PRECISION_HINT':'f32', 'INFERENCE_NUM_THREADS':4})
    actual = compiled([sample.numpy()])[0]
    np.testing.assert_allclose(actual, reference, rtol=.001, atol=.0001)
    print('1024 features verified; maximum absolute difference', float(np.max(np.abs(actual - reference))))


if __name__ == '__main__':
    main()
