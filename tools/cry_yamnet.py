"""Run the pinned YAMNet audio classifier locally on PCM16 windows."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import wave
from zipfile import ZipFile

import numpy as np
from ai_edge_litert.interpreter import Interpreter

RATE = 16000
SAMPLES = 15600
PCM_BYTES = SAMPLES * 2
MODEL_HASH = "10c95ea3eb9a7bb4cb8bddf6feb023250381008177ac162ce169694d05c317de"


class CryModel:
    def __init__(self, path):
        if hashlib.sha256(path.read_bytes()).hexdigest() != MODEL_HASH:
            raise ValueError("YAMNet model checksum does not match.")
        with ZipFile(path) as metadata:
            labels = metadata.read("yamnet_label_list.txt").decode().splitlines()
        self.cry_index = labels.index("Baby cry, infant cry")
        self.model = Interpreter(model_path=str(path), num_threads=1)
        self.model.allocate_tensors()
        self.input = self.model.get_input_details()[0]["index"]
        self.output = self.model.get_output_details()[0]["index"]

    def score(self, pcm):
        if len(pcm) != PCM_BYTES:
            raise ValueError("A window must have 15,600 samples.")
        audio = np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768.0
        self.model.set_tensor(self.input, audio)
        self.model.invoke()
        return float(self.model.get_tensor(self.output)[0, self.cry_index])


POSE_HASH = "cd7cc22fa946e5d146a7b98d496853e1923e22828d3972d579973f27f91bb105"


def pose_worker(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != POSE_HASH:
        raise ValueError("MoveNet Lightning checksum does not match.")
    model = Interpreter(model_path=str(path), num_threads=2)
    model.allocate_tensors()
    input_id = model.get_input_details()[0]["index"]
    output_id = model.get_output_details()[0]["index"]
    while True:
        data = sys.stdin.buffer.read(192 * 192 * 3)
        if not data:
            return
        model.set_tensor(input_id, np.frombuffer(data, np.uint8).reshape(1, 192, 192, 3))
        model.invoke()
        print(json.dumps(model.get_tensor(output_id)[0, 0].tolist(), allow_nan=False), flush=True)


def worker(model, size=PCM_BYTES):
    while True:
        data = sys.stdin.buffer.read(size)
        if not data:
            return
        print(model.score(data), flush=True)


def face_worker(path):
    from face_yunet import FACE_SIZE, YuNet
    model = YuNet(path)
    while True:
        frame = sys.stdin.buffer.read(FACE_SIZE * FACE_SIZE * 3)
        if not frame:
            return
        rgb = np.frombuffer(frame, np.uint8).reshape(FACE_SIZE, FACE_SIZE, 3)
        print(json.dumps(model.boxes(rgb), allow_nan=False), flush=True)


def analyze_file(model, path):
    with wave.open(str(path), "rb") as audio:
        if (audio.getframerate(), audio.getnchannels(), audio.getsampwidth()) != (RATE, 1, 2):
            raise ValueError("Use uncompressed mono PCM16 WAV at 16 kHz.")
        windows = []
        for offset in range(0, audio.getnframes() - SAMPLES + 1, SAMPLES // 2):
            audio.setpos(offset)
            data = audio.readframes(SAMPLES)
            if len(data) != PCM_BYTES:
                break
            windows.append({"start_s": offset / RATE, "score": model.score(data)})
        return windows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--worker", action="store_true")
    mode.add_argument("--pose-worker", action="store_true")
    mode.add_argument("--face-worker", action="store_true")
    mode.add_argument("--beats-worker", action="store_true")
    mode.add_argument("--sslam-worker", action="store_true")
    mode.add_argument("--wav", type=Path)
    args = parser.parse_args()
    if args.face_worker:
        face_worker(args.model)
        return
    if args.sslam_worker:
        from cry_beats import SslamCry
        worker(SslamCry(args.model), 64000)
        return
    if args.beats_worker:
        from cry_beats import BeatsCry
        worker(BeatsCry(args.model), 64000)
        return
    if args.pose_worker:
        pose_worker(args.model)
        return
    model = CryModel(args.model)
    if args.worker:
        worker(model)
    else:
        print(json.dumps(analyze_file(model, args.wav), allow_nan=False))


if __name__ == "__main__":
    main()
