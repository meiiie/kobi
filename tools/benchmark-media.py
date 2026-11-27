"""Measure KoBi models on local ESC-50 clips and two recorded videos."""
import argparse
from collections import Counter
import csv
from pathlib import Path
import subprocess
import time

from ai_edge_litert.interpreter import Interpreter
import imageio_ffmpeg
import numpy as np

from cry_yamnet import CryModel, PCM_BYTES


def decode(path, options):
    return subprocess.check_output([
        imageio_ffmpeg.get_ffmpeg_exe(), "-nostdin", "-v", "error", "-i", str(path), *options, "-"
    ])


def audio_selection(folder):
    controls = {"rain", "dog", "cat", "siren", "vacuum_cleaner", "laughing", "washing_machine", "clock_alarm"}
    selected = set()
    with (folder / "esc.csv").open(encoding="utf-8-sig") as source:
        for row in csv.DictReader(source):
            group = (row["fold"], row["category"])
            if row["category"] == "crying_baby" or (row["category"] in controls and group not in selected):
                selected.add(group)
                yield row


def compare_audio(folder, score):
    clips = []
    durations = []
    for row in audio_selection(folder):
        pcm = decode(folder / row["filename"], ["-ac", "1", "-ar", "16000", "-f", "s16le"])
        scores = []
        for i in range(0, len(pcm) - PCM_BYTES + 1, PCM_BYTES):
            start = time.perf_counter()
            scores.append(score(pcm[i:i + PCM_BYTES]))
            durations.append((time.perf_counter() - start) * 1000)
        clips.append((int(row["fold"]), row["category"] == "crying_baby", scores))
    print("Audio p50/p95 ms", np.percentile(durations, [50, 95]))
    for folds, gates in [({1, 2, 3}, [(0.65, 3), (0.65, 2), (0.50, 2), (0.35, 2)]),
                         ({4, 5}, [(0.35, 2)])]:
        for threshold, count in gates:
            results = Counter()
            for fold, target, scores in clips:
                if fold in folds:
                    detected = any(min(scores[i:i + count]) >= threshold for i in range(len(scores) - count + 1))
                    results[target, detected] += 1
            print("folds", sorted(folds), "gate", threshold, count, "(target, detected)", dict(results))


def zipformer_scorer(folder):
    import sherpa_onnx as sherpa

    model = sherpa.AudioTaggingModelConfig(num_threads=2,
        zipformer=sherpa.OfflineZipformerAudioTaggingModelConfig(model=str(folder / "model.int8.onnx")))
    classifier = sherpa.AudioTagging(sherpa.AudioTaggingConfig(
        model=model, labels=str(folder / "class_labels_indices.csv"), top_k=527))

    def score(pcm):
        stream = classifier.create_stream()
        stream.accept_waveform(16000, np.frombuffer(pcm, dtype="<i2").astype(np.float32) / 32768)
        return next(event.prob for event in classifier.compute(stream) if event.index == 23)

    return score


def compare_pose(folder, variant, size):
    worker = Interpreter(model_path=str(folder / (variant + ".tflite")), num_threads=2)
    worker.allocate_tensors()
    input_id = worker.get_input_details()[0]["index"]
    output_id = worker.get_output_details()[0]["index"]
    transform = f"fps=5,scale={size}:{size}:force_original_aspect_ratio=decrease,pad={size}:{size}:(ow-iw)/2:(oh-ih)/2"
    for name in ["dance.mp4", "flower.mp4"]:
        raw = decode(folder / name, ["-vf", transform, "-f", "rawvideo", "-pix_fmt", "rgb24"])
        times = []
        accepted = 0
        for frame in np.frombuffer(raw, np.uint8).reshape(-1, 1, size, size, 3):
            start = time.perf_counter()
            worker.set_tensor(input_id, frame)
            worker.invoke()
            points = worker.get_tensor(output_id)[0, 0]
            times.append((time.perf_counter() - start) * 1000)
            confident = points[:, 2] >= 0.35
            if confident.sum() >= 5 and confident[[5, 6, 11, 12]].sum() >= 3:
                accepted += 1
        print(variant, name, "frames above threshold", accepted, "/", len(times),
              "p50/p95 ms", np.percentile(times, [50, 95]))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path, help="esc.csv, WAVs, dance.mp4, flower.mp4, lightning/thunder.tflite")
    parser.add_argument("--yamnet", type=Path, required=True)
    parser.add_argument("--zipformer", type=Path, help="Extracted sherpa-onnx model directory")
    args = parser.parse_args()
    print("YAMNet")
    compare_audio(args.folder, CryModel(args.yamnet).score)
    if args.zipformer:
        print("Zipformer")
        compare_audio(args.folder, zipformer_scorer(args.zipformer))
    compare_pose(args.folder, "lightning", 192)
    compare_pose(args.folder, "thunder", 256)


if __name__ == "__main__":
    main()
