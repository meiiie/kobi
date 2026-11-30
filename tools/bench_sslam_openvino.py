"""Convert exported SSLAM ONNX to OpenVINO IR FP16, verify numerical parity vs PyTorch FP32,
and benchmark 2s causal window CPU latency (4 threads)."""
import hashlib
import json
from pathlib import Path
import time

import numpy as np
import openvino as ov

ROOT = Path(__file__).resolve().parents[1]


def convert_fp16(onnx_path, xml_path):
    print(f'Converting {onnx_path} -> OpenVINO IR FP16...', flush=True)
    ov.save_model(ov.convert_model(str(onnx_path)), str(xml_path), compress_to_fp16=True)


def main():
    out_dir = ROOT / '.local/infant-research/sslam-ov'
    onnx_path = out_dir / 'sslam-babycry-2s.onnx'
    xml_path = out_dir / 'sslam-babycry-2s.xml'
    bin_path = out_dir / 'sslam-babycry-2s.bin'

    convert_fp16(onnx_path, xml_path)
    xml_sha = hashlib.sha256(xml_path.read_bytes()).hexdigest()
    bin_sha = hashlib.sha256(bin_path.read_bytes()).hexdigest()
    print(f'Saved IR FP16: xml={xml_path.stat().st_size/1e3:.1f} KB ({xml_sha[:12]}), bin={bin_path.stat().st_size/1e6:.1f} MB ({bin_sha[:12]})', flush=True)

    core = ov.Core()
    compiled = core.compile_model(str(xml_path), 'CPU', {'INFERENCE_NUM_THREADS': 4})
    req = compiled.create_infer_request()

    refs = np.load(out_dir / 'parity_refs.npz')
    xs, ys_pt = refs['inputs'], refs['scores']
    ys_ov = []
    for i in range(len(xs)):
        y = float(compiled(xs[i:i + 1])[0].item())
        ys_ov.append(y)
    ys_ov = np.array(ys_ov, dtype=np.float32)
    max_diff = float(np.max(np.abs(ys_pt - ys_ov)))
    print(f'Numerical parity vs PyTorch FP32 (n={len(xs)}): max_abs_diff={max_diff:.6f}', flush=True)

    # Latency benchmark (warmup + 20 runs, reusing infer request like KoBi C++ worker)
    sample = xs[0:1]
    req.infer({0: sample})
    times = []
    for _ in range(20):
        t0 = time.perf_counter()
        req.infer({0: sample})
        times.append((time.perf_counter() - t0) * 1000.0)
    p50, p95 = np.percentile(times, [50, 95])
    print(f'OpenVINO FP16 CPU latency (4 threads, n=20): median={p50:.1f} ms, p95={p95:.1f} ms, min={min(times):.1f} ms', flush=True)

    meta = {
        'xml_sha256': xml_sha,
        'bin_sha256': bin_sha,
        'bin_mb': round(bin_path.stat().st_size / 1e6, 2),
        'max_abs_diff_vs_fp32': max_diff,
        'latency_p50_ms': round(float(p50), 1),
        'latency_p95_ms': round(float(p95), 1),
    }
    (ROOT / 'docs/model-results-2026-11-27/sslam-openvino.json').write_text(json.dumps(meta, indent=2), encoding='utf-8')


if __name__ == '__main__':
    main()
