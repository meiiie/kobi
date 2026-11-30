"""Build the portable KoBi video player from a frozen LiteRT worker and pinned models."""
import argparse
import hashlib
import importlib.metadata as metadata
import json
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile, ZIP_DEFLATED

ROOT = Path(__file__).resolve().parents[2]
NODE_SHA = "86fc4785327db5f5c7558dc6156c543b433c313e813a222e088086222ab4afa6"
YAMNET_SHA = "10c95ea3eb9a7bb4cb8bddf6feb023250381008177ac162ce169694d05c317de"
MOVENET_SHA = "cd7cc22fa946e5d146a7b98d496853e1923e22828d3972d579973f27f91bb105"


def checked(path, digest):
    allowed = (digest,) if isinstance(digest, str) else tuple(digest)
    if hashlib.sha256(path.read_bytes()).hexdigest() not in allowed:
        raise ValueError(f"Unexpected checksum: {path.name}")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["worker", "native-beats", "node-archive", "yamnet", "movenet", "face-dir", "out"]:
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--beats-dir", type=Path, default=None)
    parser.add_argument("--sslam-dir", type=Path, default=None)
    args = parser.parse_args()
    if not args.sslam_dir and not args.beats_dir:
        parser.error("Provide --sslam-dir or --beats-dir.")
    args.out.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=args.out) as temp:
        base = Path(temp)
        stage = base / "KoBi-Video"
        runtime = stage / "runtime"
        analysis = runtime / "analysis"
        if not (args.worker / "kobi-model.exe").is_file():
            raise ValueError("Build kobi-model.exe with PyInstaller first.")
        shutil.copytree(args.worker, analysis)
        if args.node_archive.is_dir():
            for name in ["node.exe", "LICENSE"]:
                shutil.copy2(args.node_archive / name, runtime / name)
        else:
            with ZipFile(args.node_archive) as node:
                for name in ["node.exe", "LICENSE"]:
                    (runtime / name).write_bytes(node.read("node-v24.22.3-win-x64/" + name))
        checked(runtime / "node.exe", NODE_SHA)
        native_libs = analysis / "_internal/openvino/libs"
        if not (native_libs / "openvino.dll").is_file():
            raise ValueError("Missing OpenVINO runtime for the native BEATs worker")
        shutil.copy2(args.native_beats / "kobi-beats.exe", native_libs)
        shutil.copy2(checked(args.yamnet, YAMNET_SHA), analysis / "yamnet.tflite")
        shutil.copy2(checked(args.movenet, MOVENET_SHA), analysis / "movenet.tflite")
        shutil.copy2(checked(args.face_dir / "yunet.onnx",
            "8f2383e4dd3cfbb4553ea8718107fc0423210dc964f9f4280604804ed2552fa4"), analysis)
        if args.sslam_dir:
            sslam_bin_sha = "ebac2824925d377f51abd0108a9f281df2ac81461ba9ec1f971eb0abdd22961b"
            if (args.sslam_dir / "sslam-babycry-2s-int8.xml").is_file():
                for name, digest in [
                    ("sslam-babycry-2s-int8.xml", "bfa3dc9253e207ab502c6e0059d2e03628ea9aa97f8e4980c55ffc8eaf42c766"),
                    ("sslam-babycry-2s-int8.bin", sslam_bin_sha),
                ]:
                    shutil.copy2(checked(args.sslam_dir / name, digest), analysis / name)
            else:
                local_xml = args.sslam_dir / "sslam-babycry-2s-local-int8.xml"
                local_bin = args.sslam_dir / "sslam-babycry-2s-local-int8.bin"
                local_manifest = args.sslam_dir / "sslam-babycry-2s-local-int8.json"
                manifest = json.loads(local_manifest.read_text(encoding="utf-8"))
                if manifest.get("bin") != sslam_bin_sha or not isinstance(manifest.get("xml"), str):
                    raise ValueError("Invalid local SSLAM manifest")
                shutil.copy2(checked(local_xml, manifest["xml"]), analysis / local_xml.name)
                shutil.copy2(checked(local_bin, sslam_bin_sha), analysis / local_bin.name)
                shutil.copy2(local_manifest, analysis / local_manifest.name)
        else:
            for name, digest in [
                ("beats-crying-2s.xml", "9a43a295f524d25b80b3671bbf343466e0385b090004f1df3df182fa58858408"),
                ("beats-crying-2s.bin", "1b5903e3ce6157ea66ebe70769e3c08f453dce3a549ba05c153e7efec11cfc7e"),
            ]:
                shutil.copy2(checked(args.beats_dir / name, digest), analysis / name)
        for directory in ["web", "lib", "design"]:
            shutil.copytree(ROOT / directory, stage / directory)
        shutil.copy2(ROOT / "server.mjs", stage)
        shutil.copy2(ROOT / "tools/windows/KoBi-Video.cmd", stage)
        scripts = stage / "tools/windows"
        scripts.mkdir(parents=True)
        shutil.copy2(ROOT / "tools/windows/Start-CanhNoiLan.ps1", scripts)
        shutil.copy2(ROOT / "tools/windows/KoBi-Camera.cmd", stage)
        licenses = stage / "licenses"
        licenses.mkdir()
        shutil.copytree(args.native_beats / "licenses", licenses / "native-beats")
        shutil.copy2(checked(args.face_dir / "YUNET-LICENSE",
            "c83b8120c50ccbd4c4f96edf53141bdd566ebb8f8e9227e415326aa1b1aba958"), licenses)
        if args.sslam_dir:
            shutil.copy2(checked(args.sslam_dir / "SSLAM-LICENSE.txt", (
                "22a4c551c8476a93b98567030820021e4f076f826661013040e547d7c4979c11",
                "7a587ac9fbfe07693ad9245e0096a7f4aa717ef07e3e7e41c163caf2da9d6774",
            )), licenses)
        else:
            shutil.copy2(checked(args.beats_dir / "BEATS-LICENSE.txt",
                "904dc4d8749877f1dba1cda48200d2462dccbeb7c134d5e4ef6fa75e0198c8fe"), licenses)
        shutil.copy2(Path(sys.base_prefix) / "LICENSE.txt", licenses / "Python.txt")
        for package in ["ai-edge-litert", "numpy", "pyinstaller", "openvino", "kaldi-native-fbank", "openvino-telemetry"]:
            dist = metadata.distribution(package)
            for item in dist.files or []:
                if any(word in item.name.upper() for word in ("LICENSE", "COPYING", "NOTICE")):
                    path = Path(dist.locate_file(item))
                    if path.is_file():
                        shutil.copy2(path, licenses / (package + "-" + "-".join(item.parts).replace("..", "_")))
        (licenses / "Models.txt").write_text(
            "YuNet, Shiqi Yu, MIT License (YUNET-LICENSE).\n"
            "https://github.com/opencv/opencv_zoo/tree/main/models/face_detection_yunet\n"
            "YAMNet and MoveNet SinglePose Lightning int8, Google, Apache License 2.0.\n"
            "https://github.com/tensorflow/models/tree/master/research/audioset/yamnet\n"
            "https://www.kaggle.com/models/google/movenet/tfLite/singlepose-lightning-tflite-int8/1\n"
            + ("SSLAM_AS2M_Finetuned (INT8 weight-compressed), Tony Alex, MIT License (SSLAM-LICENSE.txt).\n"
               "https://huggingface.co/ta012/SSLAM_AS2M_Finetuned\n" if args.sslam_dir else ""),
            encoding="utf-8")
        archive = base / "KoBi-Video-Windows-x64.zip"
        with ZipFile(archive, "w", ZIP_DEFLATED, compresslevel=6) as out:
            for path in sorted(stage.rglob("*")):
                if path.is_file():
                    out.write(path, path.relative_to(base))
        dest = args.out / archive.name
        archive.replace(dest)
        print(dest, hashlib.sha256(dest.read_bytes()).hexdigest())


if __name__ == "__main__":
    main()
