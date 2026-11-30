"""Export MIT-licensed SSLAM baby-cry inference to ONNX and save parity references."""
from pathlib import Path

import numpy as np
import torch
import torch.nn as nn

from evaluate_sslam_room import BABY_CRY_ONLY, load_eat_direct

ROOT = Path(__file__).resolve().parents[1]


class SSLAMBabyCryScalar(nn.Module):
    def __init__(self, eat_model):
        super().__init__()
        self.eat = eat_model

    def forward(self, fbank):
        # fbank: [1, 1, 208, 128] float32 -> scalar probability in [0, 1] for AudioSet idx 23 (Baby cry, infant cry)
        logits = self.eat(fbank)
        return torch.sigmoid(logits[:, BABY_CRY_ONLY])


def export_onnx(model_dir, out_dir):
    out_dir.mkdir(parents=True, exist_ok=True)
    onnx_path = out_dir / 'sslam-babycry-2s.onnx'

    print('Loading SSLAM_AS2M_Finetuned (strict=True)...', flush=True)
    eat = load_eat_direct(model_dir)
    wrapper = SSLAMBabyCryScalar(eat).eval()
    dummy = torch.zeros(1, 1, 208, 128, dtype=torch.float32)

    with torch.inference_mode():
        pt_zero = float(wrapper(dummy).item())
    print(f'PyTorch dummy score: {pt_zero:.6f}', flush=True)

    print(f'Exporting ONNX -> {onnx_path} ...', flush=True)
    torch.onnx.export(
        wrapper,
        (dummy,),
        str(onnx_path),
        input_names=['fbank'],
        output_names=['baby_cry_prob'],
        opset_version=17,
        dynamo=False,
    )
    print(f'ONNX exported: {onnx_path.stat().st_size / 1e6:.1f} MB', flush=True)
    return onnx_path, wrapper


def main():
    model_dir = ROOT / '.local/infant-research/sslam-as2m'
    out_dir = ROOT / '.local/infant-research/sslam-ov'
    _, wrapper = export_onnx(model_dir, out_dir)
    rng = np.random.default_rng(42)
    ref_inputs = []
    ref_scores = []
    for _ in range(8):
        x = rng.normal(0, 1.0, size=(1, 1, 208, 128)).astype(np.float32)
        with torch.inference_mode():
            y = float(wrapper(torch.from_numpy(x)).item())
        ref_inputs.append(x)
        ref_scores.append(y)
    np.savez(out_dir / 'parity_refs.npz', inputs=np.concatenate(ref_inputs, axis=0), scores=np.array(ref_scores, dtype=np.float32))
    print('Saved parity_refs.npz for OpenVINO FP16 conversion & verification.', flush=True)


if __name__ == '__main__':
    main()
