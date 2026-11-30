"""Prepare KoBi's four source-checkout models and launch the local Node server."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from cry_beats import LOCAL_SSLAM_NAME, sha256, sslam_hashes, verify_sslam
from cry_yamnet import MODEL_HASH, POSE_HASH
from face_yunet import SHA256 as YUNET_HASH

ROOT = Path(__file__).resolve().parents[1]
MODELS = {
    'yamnet.tflite': (
        'https://storage.googleapis.com/download.tensorflow.org/models/tflite/task_library/'
        'audio_classification/android/lite-model_yamnet_classification_tflite_1.tflite', MODEL_HASH),
    'movenet.tflite': (
        'https://media.githubusercontent.com/media/STMicroelectronics/stm32ai-modelzoo/'
        '1423c78953a830903485135febe1dd98ff31aed8/pose_estimation/movenet/'
        'Public_pretrainedmodel_custom_dataset/custom_dataset_person_17kpts/'
        'movenet_lightning_a100_192/movenet_singlepose_lightning_a100_192_int8.tflite', POSE_HASH),
    'yunet.onnx': (
        'https://media.githubusercontent.com/media/opencv/opencv_zoo/'
        '48b10fa505aeb51fbd127fc60a5c660040e823b7/models/face_detection_yunet/'
        'face_detection_yunet_2023mar.onnx', YUNET_HASH),
}
SSLAM_SOURCE = ('https://huggingface.co/ta012/SSLAM_AS2M_Finetuned/resolve/'
                '4500c5d989436b57b0621418fa49a54ca2ed8dff/')
SSLAM_CHECKPOINT = {
    'config.json': '1ef430641081c2dc8bb558aece34f278083b69b3701ac4dde36765f539781be9',
    'configuration_eat.py': '761f19555f0d53aa7725ffb83a6e4eec652af97244134ea5147edca71be9b9e5',
    'model_core.py': 'f0157ab1d7f59e07db6da9d7845099dac7b818e1ea69322936da83364d8a2768',
    'eat_model.py': '9a836c65a7e02e7b3df80cca93324ff96d50b3c380a777c393803671e17faf37',
    'model.safetensors': '2049e9cf7afc48dda0319964f3c58736b99a5b8871013b5267601e312f5c11e8',
}


def log(message):
    try:
        print(message, flush=True)
    except UnicodeEncodeError:
        encoding = getattr(sys.stdout, 'encoding', None) or 'utf-8'
        print(message.encode(encoding, errors='replace').decode(encoding), flush=True)


def fetch(path, url, expected):
    if path.is_file() and sha256(path) == expected:
        return
    log(f'Tải {path.name}...')
    with TemporaryDirectory(dir=path.parent) as staging:
        downloaded = Path(staging) / path.name
        with urlopen(url, timeout=60) as response, downloaded.open('wb') as stream:
            shutil.copyfileobj(response, stream, length=1024 * 1024)
        if sha256(downloaded) != expected:
            raise ValueError(f'SHA-256 không khớp: {path.name}')
        downloaded.replace(path)


def prepare_sslam(directory):
    output = directory / LOCAL_SSLAM_NAME
    try:
        verify_sslam(output)
        return output
    except (FileNotFoundError, ValueError):
        pass

    import torch

    from bench_sslam_openvino import convert_fp16
    from export_sslam_openvino import export_onnx
    from quantize_and_eval_sslam_int8 import compress_int8

    checkpoint = directory / 'checkpoint'
    checkpoint.mkdir(parents=True, exist_ok=True)
    for name, expected in SSLAM_CHECKPOINT.items():
        fetch(checkpoint / name, SSLAM_SOURCE + name, expected)

    torch.set_num_threads(4)
    with TemporaryDirectory(dir=directory) as staging:
        work = Path(staging)
        onnx_path, _ = export_onnx(checkpoint, work)
        fp16 = work / 'sslam-fp16.xml'
        int8 = work / output.name
        convert_fp16(onnx_path, fp16)
        compress_int8(fp16, int8)
        manifest = int8.with_suffix('.json')
        manifest.write_text(json.dumps(sslam_hashes(int8), indent=2) + '\n', encoding='utf-8')
        for suffix in ('.xml', '.bin', '.json'):
            int8.with_suffix(suffix).replace(output.with_suffix(suffix))
    verify_sslam(output)
    log(f'SSLAM INT8 tự dựng: {output.relative_to(ROOT)}')
    return output


def main():
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            stream.reconfigure(encoding='utf-8', errors='replace')
    directory = ROOT / '.local/source-models'
    directory.mkdir(parents=True, exist_ok=True)
    for name, (url, expected) in MODELS.items():
        fetch(directory / name, url, expected)

    sslam = prepare_sslam(directory)
    env = {
        **os.environ,
        'BABY_CRY_PY': sys.executable,
        'BABY_CRY_MODEL': str(directory / 'yamnet.tflite'),
        'BABY_POSE_MODEL': str(directory / 'movenet.tflite'),
        'BABY_FACE_MODEL': str(directory / 'yunet.onnx'),
        'BABY_BEATS_MODEL': str(sslam),
    }
    try:
        return subprocess.call(['node', 'server.mjs'], cwd=ROOT, env=env)
    except KeyboardInterrupt:
        return 130


if __name__ == '__main__':
    raise SystemExit(main())
