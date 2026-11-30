from fractions import Fraction
from io import BytesIO
import json
from pathlib import Path
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, skipUnless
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
        SimpleNamespace(kind=p.stream.type, dts=p.dts * p.time_base, pts=p.pts * p.time_base,
                        duration=p.duration * p.time_base, keyframe=p.is_keyframe)
        for p in container.demux() if p.dts is not None
    ]


def make_clip(path, codec, timestamps, audio_codec=None):
    with av.open(str(path), "w") as container:
        video = container.add_stream(codec, rate=25)
        video.width, video.height = 64, 48
        video.pix_fmt = "yuv420p"
        video.codec_context.time_base = Fraction(1, 1000)
        if codec == "libx264":
            video.options = {"g": "100", "sc_threshold": "0", "tune": "zerolatency", "profile": "high"}
        elif codec == "libx265":
            if path.suffix == ".mp4":
                video.codec_tag = "hev1"
            video.options = {
                "preset": "ultrafast",
                "x265-params": "keyint=100:min-keyint=100:scenecut=0:bframes=0:level-idc=4:"
                               "pools=none:frame-threads=1:log-level=error",
            }
        packets = []
        for timestamp in timestamps:
            frame = av.VideoFrame(64, 48, "yuv420p")
            for plane in frame.planes:
                plane.update(bytes([128]) * plane.buffer_size)
            frame.pts, frame.time_base = timestamp, Fraction(1, 1000)
            packets.extend(video.encode(frame))
        packets.extend(video.encode())
        if audio_codec:
            rate, samples, sample_fmt = (16000, 1024, "fltp") if audio_codec == "aac" else (8000, 160, "s16")
            stream = container.add_stream(audio_codec, rate=rate)
            stream.layout = "mono"
            for pts in range(0, timestamps[-1] * rate // 1000, samples):
                if rate // 2 <= pts < rate * 5 // 6:
                    continue
                frame = av.AudioFrame(format=sample_fmt, layout="mono", samples=samples)
                frame.planes[0].update(bytes(frame.planes[0].buffer_size))
                frame.pts, frame.time_base, frame.sample_rate = pts, Fraction(1, rate), rate
                packets.extend(stream.encode(frame))
            packets.extend(stream.encode())
        for packet in sorted(packets, key=lambda p: p.dts * p.time_base):
            container.mux(packet)


class RtspBridgeTests(TestCase):
    def run_bridge(self, path, **config):
        result = subprocess.run(
            [sys.executable, str(Path(rtsp_bridge.__file__))],
            input=json.dumps({"test_file": str(path), **config}).encode() + b"\n",
            capture_output=True, check=True, timeout=15,
        )
        return json.loads(result.stderr), result.stdout

    def check_mp4(self, data, status, video_tag="avc1", audio_rate=None):
        self.assertTrue(status["ready"])
        with av.open(BytesIO(data), "r") as output:
            video = output.streams.video[0]
            extra = video.codec_context.extradata
            self.assertEqual(extra[0], 1)
            self.assertEqual(video.codec_context.codec_tag, video_tag)
            codecs = rtsp_bridge.hevc_codec_string(extra) if video_tag == "hvc1" else f"avc1.{extra[1:4].hex()}"
            if audio_rate is not None:
                audio = output.streams.audio[0].codec_context
                self.assertEqual((audio.name, audio.codec_tag, audio.sample_rate), ("aac", "mp4a", audio_rate))
                codecs += ", mp4a.40.2"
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
            make_clip(path, "libx264", list(range(0, 4800, 40)), audio_codec="aac")
            status, data = self.run_bridge(path)
            self.check_aac_copy(path, data)
        self.assertEqual(status["video"], "h264-copy")
        self.assertEqual(status["audio"], "aac-copy")
        packets = self.check_mp4(data, status, audio_rate=16000)
        self.assertEqual([p.dts for p in packets if p.kind == "video" and p.keyframe], [0, 4])

    @skipUnless("libx265" in av.codecs_available, "PyAV has no HEVC encoder")
    def test_hevc_long_gop_copies_as_hvc1_or_defaults_to_h264(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "long-gop-hevc.mp4"
            make_clip(path, "libx265", list(range(0, 4800, 40)), audio_codec="aac")
            with av.open(str(path)) as source:
                self.assertEqual(source.streams.video[0].codec_context.codec_tag, "hev1")
                source_video = [bytes(p) for p in source.demux(video=0) if p.size]
            status, data = self.run_bridge(path, accept_hevc=True)
            self.assertEqual((status["video"], status["audio"]), ("hevc-copy", "aac-copy"))
            packets = self.check_mp4(data, status, video_tag="hvc1", audio_rate=16000)
            self.assertEqual([p.dts for p in packets if p.kind == "video" and p.keyframe], [0, 4])
            with av.open(BytesIO(data)) as output:
                self.assertEqual([bytes(p) for p in output.demux(video=0) if p.size], source_video)
            self.check_aac_copy(path, data)

            status, data = self.run_bridge(path)
            self.assertEqual((status["video"], status["audio"]), ("hevc->h264", "aac-copy"))
            packets = self.check_mp4(data, status, audio_rate=16000)
            self.assertEqual(sum(p.kind == "video" for p in packets), len(source_video))
            self.check_aac_copy(path, data)

    @skipUnless("libx265" in av.codecs_available, "PyAV has no HEVC encoder")
    def test_annex_b_hevc_muxes_as_decodable_hvc1(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "long-gop.ts"
            make_clip(path, "libx265", list(range(0, 4800, 40)))
            with av.open(str(path)) as source:
                extra = source.streams.video[0].codec_context.extradata
                self.assertTrue(extra.startswith((b"\x00\x00\x01", b"\x00\x00\x00\x01")))
            status, data = self.run_bridge(path, accept_hevc=True)
        self.assertEqual(status["video"], "hevc-copy")
        self.check_mp4(data, status, video_tag="hvc1")
        with av.open(BytesIO(data)) as output:
            self.assertEqual(len(list(output.decode(video=0))), 120)

    def check_aac_copy(self, path, data, repeats=1):
        with av.open(str(path)) as source:
            stream = source.streams.audio[0]
            frame_duration = Fraction(stream.codec_context.frame_size, stream.codec_context.sample_rate)
            source_packets = [p for p in source.demux(stream) if p.size and p.pts * p.time_base + frame_duration > 0]
        with av.open(BytesIO(data)) as output:
            packets = [p for p in output.demux(audio=0) if p.size]
            self.assertEqual([bytes(p) for p in packets], [bytes(p) for p in source_packets] * repeats)
            times = [p.dts * p.time_base for p in packets]
            self.assertTrue(all(p.pts == p.dts for p in packets))
        self.assertTrue(all(end - start >= frame_duration for start, end in zip(times, times[1:])))
        source_times = [p.pts * p.time_base for p in source_packets]
        for start in range(0, len(times), len(source_times)):
            self.assertEqual([t - times[start] for t in times[start:start + len(source_times)]],
                             [t - source_times[0] for t in source_times])

    def test_transcode_vfr_and_keep_audio_gap_on_the_media_clock(self):
        timestamps = [0]
        for step in [40, 100, 67, 100] * 12:
            timestamps.append(timestamps[-1] + step)
        with TemporaryDirectory() as directory:
            path = Path(directory) / "variable.mp4"
            make_clip(path, "mpeg4", timestamps, audio_codec="aac")
            status, data = self.run_bridge(path)
        self.assertEqual(status["video"], "mpeg4->h264")
        self.assertEqual(status["audio"], "aac-copy")
        packets = self.check_mp4(data, status, audio_rate=16000)
        video = [p for p in packets if p.kind == "video"]
        audio = [float(p.dts) for p in packets if p.kind == "audio"]
        self.assertEqual([round((p.pts - video[0].pts) * 1000) for p in video], timestamps)
        self.assertTrue(all(end > start for start, end in zip(audio, audio[1:])))
        self.assertTrue(any(end - start > 0.12 for start, end in zip(audio, audio[1:])))
        self.assertLess(abs(audio[-1] - timestamps[-1] / 1000), 0.12)

    def test_transcode_mpeg4_and_g711(self):
        with TemporaryDirectory() as directory:
            path = Path(directory) / "g711.nut"
            make_clip(path, "mpeg4", list(range(0, 4800, 40)), audio_codec="pcm_alaw")
            status, data = self.run_bridge(path, accept_hevc=True)
        self.assertEqual((status["video"], status["audio"]), ("mpeg4->h264", "pcm_alaw->aac"))
        packets = self.check_mp4(data, status, audio_rate=48000)
        self.assertEqual(sum(p.kind == "video" for p in packets), 120)
        audio = [p.dts for p in packets if p.kind == "audio"]
        self.assertTrue(all(end > start for start, end in zip(audio, audio[1:])))
        self.assertTrue(any(end - start > 0.12 for start, end in zip(audio, audio[1:])))
        self.assertLess(abs(audio[-1] - Fraction(476, 100)), 0.12)

    def test_codec_string_accepts_avcc_and_annex_b(self):
        self.assertEqual(rtsp_bridge.h264_codec_string(b"\x01\x64\x00\x28"), "avc1.640028")
        self.assertEqual(rtsp_bridge.h264_codec_string(b"\x00\x00\x01\x68\x01\x00\x00\x00\x01\x67\x4d\x40\x1f"),
                         "avc1.4d401f")
        self.assertEqual(rtsp_bridge.h264_codec_string(None), "avc1.42e01e")

    def test_hevc_codec_string_accepts_hvcc_and_annex_b_sps(self):
        profile = bytes.fromhex("a4 24000000 90 00 00 8c 00 00 99")
        hvcc = b"\x01" + profile + bytes(9)
        sps = bytes.fromhex("4201 01 a4 2400000300 9000008c000099")
        annex_b = b"\x00\x00\x01\x40\x01\x0c\x00\x00\x00\x01" + sps + b"\x00\x00\x01\x44\x01"
        for extradata in (hvcc, annex_b):
            self.assertEqual(rtsp_bridge.hevc_codec_string(extradata), "hvc1.B4.24.H153.90.00.00.8C")
        for extradata in (None, b"\x01\x01", b"\x00\x00\x01\x42\x01"):
            self.assertEqual(rtsp_bridge.hevc_codec_string(extradata), "hvc1.1.6.L120.90")

    def test_aac_copy_requires_audio_specific_config(self):
        codec = SimpleNamespace(name="aac", sample_rate=16000, extradata=b"\x14\x08")
        self.assertEqual(rtsp_bridge.aac_object_type(codec), 2)
        for extradata in (None, b"\x14", b"\x16\x88", b"\x17\x88", b"\xf8\x10"):
            with self.subTest(extradata=extradata):
                codec.extradata = extradata
                self.assertIsNone(rtsp_bridge.aac_object_type(codec))

    def test_reconnect_keeps_one_muxer_and_monotonic_timestamps(self):
        output = BytesIO()
        delays = [0.5, 1, 2, 3, 5, 5, 8, 10, 15, 15, 20, 20]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "restart.mp4"
            make_clip(path, "libx264", list(range(0, 1200, 40)), audio_codec="aac")

            def disconnect_after_packets(container):
                def demux(streams):
                    yield from container.demux(streams)
                    raise av.error.OSError(5, "simulated read error")

                return SimpleNamespace(streams=container.streams, demux=demux, close=container.close)

            with (
                av.open(str(path)) as initial,
                av.open(str(path)) as resumed,
                patch.object(rtsp_bridge.sys, "stdout", SimpleNamespace(buffer=output)),
                patch.object(rtsp_bridge, "emit_status") as ready,
                patch.object(rtsp_bridge, "sleep") as sleep,
                patch.object(rtsp_bridge, "open_source", side_effect=[
                    (disconnect_after_packets(initial), "/sample"),
                    *[RuntimeError("simulated disconnect")] * (len(delays) - 1),
                    (resumed, "/sample"),
                    *[RuntimeError("simulated disconnect")] * len(delays),
                ]) as source,
            ):
                rtsp_bridge.stream_camera({})
            self.check_aac_copy(path, output.getvalue(), repeats=2)
        self.assertEqual(source.call_count, 1 + 2 * len(delays))
        self.assertEqual([call.args[0] for call in sleep.call_args_list], delays * 2)
        ready.assert_called_once()
        self.assertEqual(ready.call_args.args[0]["audio"], "aac-copy")
        data = output.getvalue()
        self.assertEqual(sum(kind == b"moov" for kind, _ in boxes(data)), 1)
        with av.open(BytesIO(data), "r") as reopened:
            packets = packet_times(reopened)
        video = [p for p in packets if p.kind == "video"]
        self.assertEqual(len(video), 60)
        self.assertEqual(sum(p.keyframe for p in video), 2)
        self.assertEqual(video[30].dts, Fraction(1216, 1000))  # The first source's final AAC packet ends here.
        for kind in ("video", "audio"):
            times = [p.dts for p in packets if p.kind == kind]
            self.assertTrue(all(end > start for start, end in zip(times, times[1:])))
