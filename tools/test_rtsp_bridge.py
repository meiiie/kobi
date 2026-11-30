from fractions import Fraction
from io import BytesIO
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

import av

import rtsp_bridge


def boxes(data):
    while len(data) >= 8:
        size, kind = struct.unpack_from(">I4s", data)
        yield kind, data[8:size]
        data = data[size:]


def video_fragment_times(data):
    for kind, moof in boxes(data):
        if kind != b"moof":
            continue
        for kind, traf in boxes(moof):
            if kind != b"traf":
                continue
            track = dict(boxes(traf))
            if struct.unpack_from(">I", track[b"tfhd"], 4)[0] == 1:
                tfdt = track[b"tfdt"]
                yield struct.unpack_from(">Q" if tfdt[0] else ">I", tfdt, 4)[0]


def packet_times(container):
    return [
        SimpleNamespace(kind=p.stream.type, dts=p.dts * p.time_base, pts=p.pts * p.time_base, keyframe=p.is_keyframe)
        for p in container.demux() if p.dts is not None
    ]


def make_clip(path, codec, timestamps, audio=False):
    with av.open(str(path), "w") as container:
        video = container.add_stream(codec, rate=25)
        video.width, video.height = 64, 48
        video.pix_fmt = "yuv420p"
        video.codec_context.time_base = Fraction(1, 1000)
        if codec == "libx264":
            video.options = {"g": "100", "sc_threshold": "0", "tune": "zerolatency", "profile": "high"}
        packets = []
        for timestamp in timestamps:
            frame = av.VideoFrame(64, 48, "yuv420p")
            for plane in frame.planes:
                plane.update(bytes([128]) * plane.buffer_size)
            frame.pts, frame.time_base = timestamp, Fraction(1, 1000)
            packets.extend(video.encode(frame))
        packets.extend(video.encode())
        if audio:
            stream = container.add_stream("aac", rate=48000)
            stream.layout = "mono"
            for pts in range(0, timestamps[-1] * 48, 1024):
                if 24000 <= pts < 40000:
                    continue
                frame = av.AudioFrame(format="fltp", layout="mono", samples=1024)
                frame.planes[0].update(bytes(frame.planes[0].buffer_size))
                frame.pts, frame.time_base, frame.sample_rate = pts, Fraction(1, 48000), 48000
                packets.extend(stream.encode(frame))
            packets.extend(stream.encode())
        for packet in sorted(packets, key=lambda p: p.dts * p.time_base):
            container.mux(packet)


class RtspBridgeTests(TestCase):
    def run_bridge(self, path):
        result = subprocess.run(
            [sys.executable, str(Path(rtsp_bridge.__file__))],
            input=json.dumps({"test_file": str(path)}).encode() + b"\n",
            capture_output=True, check=True, timeout=15,
        )
        return json.loads(result.stderr), result.stdout

    def check_mp4(self, data, status, audio=False):
        self.assertTrue(status["ready"])
        with av.open(BytesIO(data), "r") as output:
            video = output.streams.video[0]
            extra = video.codec_context.extradata
            self.assertEqual(extra[0], 1)
            codecs = f"avc1.{extra[1:4].hex()}" + (", mp4a.40.2" if audio else "")
            self.assertEqual(status["mime"], f'video/mp4; codecs="{codecs}"')
            fragment_times = [float(pts * video.time_base) for pts in video_fragment_times(data)]
            self.assertGreater(len(fragment_times), 10)
            steps = [end - start for start, end in zip(fragment_times, fragment_times[1:])]
            self.assertTrue(any(0.098 <= step <= 0.125 for step in steps), steps)
            self.assertLess(max(steps), 0.21)
            return packet_times(output)

    def test_copy_long_gop_and_report_actual_codecs(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "long-gop.mp4"
            make_clip(path, "libx264", list(range(0, 4800, 40)))
            status, data = self.run_bridge(path)
        self.assertEqual(status["video"], "h264-copy")
        packets = self.check_mp4(data, status)
        self.assertEqual([float(p.dts) for p in packets if p.keyframe], [0, 4])

    def test_transcode_vfr_and_keep_audio_gap_on_the_media_clock(self):
        timestamps = [0]
        for step in [40, 100, 67, 100] * 12:
            timestamps.append(timestamps[-1] + step)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "variable.mp4"
            make_clip(path, "mpeg4", timestamps, audio=True)
            status, data = self.run_bridge(path)
        self.assertEqual(status["video"], "mpeg4->h264")
        packets = self.check_mp4(data, status, audio=True)
        video = [p for p in packets if p.kind == "video"]
        audio = [float(p.dts) for p in packets if p.kind == "audio"]
        self.assertEqual([round((p.pts - video[0].pts) * 1000) for p in video], timestamps)
        self.assertTrue(all(end > start for start, end in zip(audio, audio[1:])))
        self.assertTrue(any(end - start > 0.12 for start, end in zip(audio, audio[1:])))
        self.assertLess(abs(audio[-1] - timestamps[-1] / 1000), 0.12)

    def test_codec_string_accepts_avcc_and_annex_b(self):
        self.assertEqual(rtsp_bridge.h264_codec_string(b"\x01\x64\x00\x28"), "avc1.640028")
        self.assertEqual(rtsp_bridge.h264_codec_string(b"\x00\x00\x01\x68\x01\x00\x00\x00\x01\x67\x4d\x40\x1f"),
                         "avc1.4d401f")
        self.assertEqual(rtsp_bridge.h264_codec_string(None), "avc1.42e01e")

    def test_reconnect_keeps_one_muxer_and_monotonic_timestamps(self):
        output = BytesIO()
        with TemporaryDirectory() as directory:
            path = Path(directory) / "restart.mp4"
            make_clip(path, "libx264", list(range(0, 800, 40)), audio=True)

            def disconnect_after_packets(container):
                def demux(streams):
                    yield from container.demux(streams)
                    raise av.error.OSError(5, "simulated read error")

                return SimpleNamespace(streams=container.streams, demux=demux, close=container.close)

            with (
                patch.object(rtsp_bridge.sys, "stdout", SimpleNamespace(buffer=output)),
                patch.object(rtsp_bridge, "emit_status") as ready,
                patch.object(rtsp_bridge, "sleep") as sleep,
                patch.object(rtsp_bridge, "open_source", side_effect=[
                    (disconnect_after_packets(av.open(str(path))), "/sample"), (av.open(str(path)), "/sample"),
                    *[RuntimeError("simulated disconnect")] * 5,
                ]) as source,
            ):
                rtsp_bridge.stream_camera({})
        self.assertEqual(source.call_count, 7)
        self.assertEqual([call.args[0] for call in sleep.call_args_list], [0.5, 0.5, 1, 2, 3, 4])
        ready.assert_called_once()
        data = output.getvalue()
        self.assertEqual(sum(kind == b"moov" for kind, _ in boxes(data)), 1)
        with av.open(BytesIO(data), "r") as reopened:
            packets = packet_times(reopened)
        video = [p for p in packets if p.kind == "video"]
        self.assertEqual(len(video), 40)
        self.assertEqual(sum(p.keyframe for p in video), 2)
        self.assertEqual(video[20].dts - video[19].dts, Fraction(1, 25))
        for kind in ("video", "audio"):
            times = [p.dts for p in packets if p.kind == kind]
            self.assertTrue(all(end > start for start, end in zip(times, times[1:])))
