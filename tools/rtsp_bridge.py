"""Local-first RTSP (IP camera) to fragmented MP4 (H.264 or HEVC + AAC) using PyAV.
Reads camera credentials as a single JSON line from stdin (never CLI argv) and writes
live fragmented MP4 bytes to stdout for KoBi's loopback PC Hub viewer."""
import ipaddress
import json
import re
import sys
from collections import deque
from fractions import Fraction
from time import sleep
from urllib.parse import quote

import av

DEFAULT_PATHS = (
    "/h264/ch1/main/av_stream",
    "/Streaming/Channels/101",
    "/h264_stream",
    "/ch1/main",
    "/",
)
VIDEO_TIME_BASE = Fraction(1, 90000)
AUDIO_TIME_BASE = Fraction(1, 48000)
RECONNECT_DELAYS = (0.5, 1, 2, 3, 5, 5, 8, 10, 15, 15, 20, 20)


class SourceError(Exception):
    pass


class PipeWriter:
    def __init__(self, stream):
        self.stream = stream

    def write(self, data):
        n = self.stream.write(data)
        self.stream.flush()
        return n


def is_private_ipv4(host: str) -> bool:
    try:
        addr = ipaddress.IPv4Address(host)
        return addr.is_private and not addr.is_loopback and not addr.is_link_local
    except ValueError:
        return False


def emit_status(payload: dict):
    sys.stderr.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stderr.flush()


def open_source(cfg: dict):
    # Allow local file test path only when explicitly flagged by automated tests
    if cfg.get("test_file"):
        return av.open(cfg["test_file"]), cfg["test_file"]

    ip = str(cfg.get("ip", "")).strip()
    if not is_private_ipv4(ip):
        raise SourceError("Chỉ hỗ trợ địa chỉ IPv4 mạng nội bộ (192.168.x.x / 10.x / 172.16-31.x).")
    port = int(cfg.get("port") or 554)
    if not (1 <= port <= 65535):
        raise SourceError("Cổng RTSP không hợp lệ.")
    user = str(cfg.get("user") or "admin").strip()
    password = str(cfg.get("password") or "")
    custom_path = str(cfg.get("path") or "").strip()
    paths = (custom_path,) if custom_path else DEFAULT_PATHS
    creds = f"{quote(user, safe='')}:{quote(password, safe='')}@" if user else ""
    opts = {
        "rtsp_transport": "tcp",
        "timeout": "5000000",
        "fflags": "nobuffer+discardcorrupt",
        "flags": "low_delay",
        "max_delay": "500000",
        "analyzeduration": "600000",
        "probesize": "400000",
    }
    last_err = None
    for path in paths:
        if not path.startswith("/"):
            path = "/" + path
        url = f"rtsp://{creds}{ip}:{port}{path}"
        try:
            container = av.open(url, options=opts, timeout=6.0)
            if container.streams.video:
                return container, path
            container.close()
        except Exception as err:
            last_err = err
            msg = str(err).lower()
            if "401" in msg or "unauthorized" in msg:
                raise SourceError("Sai tài khoản hoặc mã xác thực (Verification Code) của camera.")
    raise SourceError(f"Không mở được luồng RTSP ({type(last_err).__name__ if last_err else 'timeout'}).")


def h264_codec_string(extradata):
    if extradata:
        if len(extradata) >= 4 and extradata[0] == 1:
            return f"avc1.{extradata[1:4].hex()}"
        sps = re.search(rb"\x00\x00(?:\x00)?\x01[\x27\x47\x67](.{3})", extradata, re.DOTALL)
        if sps:
            return f"avc1.{sps[1].hex()}"
    return "avc1.42e01e"


def hevc_codec_string(extradata):
    if extradata and extradata[0] == 1 and len(extradata) >= 22:
        profile = extradata[1:13]
    else:
        profile = b""
        for nal in re.split(rb"\x00\x00(?:\x00)?\x01", extradata or b"")[1:]:
            if nal and ((nal[0] & 0x7e) >> 1) == 33:
                rbsp = nal[2:].replace(b"\x00\x00\x03", b"\x00\x00")
                if len(rbsp) >= 13:
                    profile = rbsp[1:13]
                    break
        if not profile:
            return "hvc1.1.6.L120.90"

    space = ("", "A", "B", "C")[profile[0] >> 6]
    profile_idc = profile[0] & 0x1f
    flags = int.from_bytes(profile[1:5], "big")
    compatibility = int(f"{flags:032b}"[::-1], 2)
    tier = "H" if profile[0] & 0x20 else "L"
    constraints = "".join(f".{byte:02X}" for byte in profile[5:11].rstrip(b"\x00"))
    return f"hvc1.{space}{profile_idc}.{compatibility:X}.{tier}{profile[11]}{constraints}"


def aac_object_type(codec):
    # MP4 packet copy needs a usable AudioSpecificConfig and sample clock.
    data = codec.extradata
    if codec.name != "aac" or not codec.sample_rate or len(data or b"") < 2:
        return None
    header = int.from_bytes(data[:2], "big")
    object_type = header >> 11
    if object_type == 31:
        object_type = 32 + ((header >> 5) & 63)
        freq_index = (header >> 1) & 15
        minimum_bytes = 3
    else:
        freq_index = (header >> 7) & 15
        minimum_bytes = 2
    if freq_index == 15:
        minimum_bytes += 3  # Explicit 24-bit sampling frequency.
    if freq_index in (13, 14) or len(data) < minimum_bytes:
        return None
    return object_type or None


def media_time(pts, time_base):
    return pts * time_base if pts is not None and time_base else None


def source_packets(inp, streams, reconnect):
    try:
        yield from inp.demux(streams)
    except av.error.FFmpegError:
        if not reconnect:
            raise


class StreamClock:
    def __init__(self, frame_step, audio_time_base=AUDIO_TIME_BASE):
        self.frame_step = frame_step
        self.audio_time_base = audio_time_base
        self.last_v_dts = None
        self.a_pts = 0

    def begin_source(self):
        self.v_base = None
        self.v_shift = 0
        self.audio_started = False
        self.offset = Fraction(0)
        if self.last_v_dts is not None:
            self.offset = max((self.last_v_dts + self.frame_step) * VIDEO_TIME_BASE,
                              self.a_pts * self.audio_time_base)

    def video(self, time):
        if self.v_base is None:
            self.v_base = time
        dts = round((time - self.v_base + self.offset) / VIDEO_TIME_BASE) + self.v_shift
        if self.last_v_dts is not None and dts <= self.last_v_dts:
            next_dts = self.last_v_dts + self.frame_step
            self.v_shift += next_dts - dts
            dts = next_dts
        self.last_v_dts = dts
        return dts

    def audio(self, time, samples, *, preserve_gaps=False):
        if time is not None:
            target = round((time - self.v_base + self.offset) / self.audio_time_base)
            jitter = 0 if preserve_gaps or not self.audio_started else 5760
            if target > self.a_pts + jitter:
                self.a_pts = target
        self.audio_started = True
        pts = self.a_pts
        self.a_pts += samples
        return pts


def mux_source(inp, out, out_v, out_a, copy_video, copy_audio, clock, reconnect):
    in_v = inp.streams.video[0]
    in_a = inp.streams.audio[0] if out_a is not None and inp.streams.audio else None
    if not copy_video:
        in_v.thread_type = "AUTO"
        in_v.codec_context.thread_count = 4
    resampler = av.AudioResampler(format="fltp", layout="mono", rate=48000) if in_a and not copy_audio else None
    # Frame threading delays the first decoded picture by a few packets.
    pending_audio = deque(maxlen=64) if in_a and not copy_video else None

    def mux_audio(packet):
        packet_time = media_time(packet.pts if packet.pts is not None else packet.dts, packet.time_base)
        if copy_audio:
            if not packet.size:
                return
            time_base = clock.audio_time_base
            samples = in_a.codec_context.frame_size
            if not samples:
                duration = media_time(packet.duration, packet.time_base)
                samples = round(duration / time_base) if duration else 1024
            if packet_time is not None and packet_time + samples * time_base <= clock.v_base:
                return
            packet.pts = packet.dts = clock.audio(packet_time, samples, preserve_gaps=True)
            packet.duration = samples
            packet.stream = out_a
            packet.time_base = time_base
            out.mux(packet)
            return
        try:
            frames = packet.decode()
        except av.error.InvalidDataError:
            return
        for frame in frames:
            time = media_time(frame.pts, frame.time_base)
            if time is None:
                time = packet_time
            if time is not None:
                packet_time = time + Fraction(frame.samples, frame.sample_rate)
                if packet_time <= clock.v_base:
                    continue
            # The output clock owns timestamps across decoder/resampler resets.
            frame.pts = None
            for resampled in resampler.resample(frame):
                resampled.pts = clock.audio(time, resampled.samples)
                resampled.time_base = clock.audio_time_base
                for encoded in out_a.encode(resampled):
                    out.mux(encoded)

    clock.begin_source()
    for packet in source_packets(inp, [in_v] + ([in_a] if in_a else []), reconnect):
        if packet.stream != in_v:
            if clock.v_base is not None:
                mux_audio(packet)
            elif pending_audio is not None and packet.size:
                pending_audio.append(packet)
            continue

        packet_time = media_time(packet.pts if packet.pts is not None else packet.dts, packet.time_base)
        if copy_video:
            time = media_time(packet.dts if packet.dts is not None else packet.pts, packet.time_base)
            if time is None or (clock.v_base is None and not packet.is_keyframe):
                continue
            composition = max(0, round((packet_time - time) / VIDEO_TIME_BASE))
            if packet.duration:
                packet.duration = round(packet.duration * packet.time_base / VIDEO_TIME_BASE)
            packet.dts = clock.video(time)
            packet.pts = packet.dts + composition
            packet.stream = out_v
            packet.time_base = VIDEO_TIME_BASE
            out.mux(packet)
        else:
            for frame in packet.decode():
                first = clock.v_base is None
                time = media_time(frame.pts, frame.time_base)
                if time is None:
                    time = packet_time
                if time is None or (first and not frame.key_frame):
                    continue
                duration = media_time(frame.duration, frame.time_base)
                frame = frame.reformat(width=out_v.width, height=out_v.height, format="yuv420p",
                                       interpolation="FAST_BILINEAR")
                frame.pict_type = av.video.frame.PictureType.I if first else av.video.frame.PictureType.NONE
                frame.pts = clock.video(time)
                frame.time_base = VIDEO_TIME_BASE
                for encoded in out_v.encode(frame):
                    # x264 leaves the packet duration unset even for VFR input.
                    if duration:
                        encoded.duration = round(duration / encoded.time_base)
                    out.mux(encoded)
                while pending_audio:
                    mux_audio(pending_audio.popleft())


def reopen_source(cfg, used_path, video_config, audio_config, delays):
    for delay in delays:
        sleep(delay)
        try:
            inp, _ = open_source({**cfg, "path": used_path})
        except (SourceError, RuntimeError, av.error.FFmpegError):
            continue
        video = inp.streams.video[0].codec_context
        audio = inp.streams.audio[0].codec_context if inp.streams.audio else None
        current_audio = (audio.name, audio.extradata, audio.sample_rate) if audio is not None else None
        if ((video_config is None or video_config == (video.name, video.extradata))
                and (audio_config is None or audio_config == current_audio)):
            return inp
        inp.close()
    return None


def stream_camera(cfg: dict):
    inp, used_path = open_source(cfg)
    out = None
    try:
        in_v = inp.streams.video[0]
        in_a = inp.streams.audio[0] if inp.streams.audio else None

        out = av.open(
            PipeWriter(sys.stdout.buffer),
            mode="w",
            format="mp4",
            options={
                "movflags": "frag_keyframe+empty_moov+default_base_moof+omit_tfhd_offset",
                "frag_duration": "100000",
                "flush_packets": "1",
                "max_interleave_delta": "100000",
                "avoid_negative_ts": "disabled",
            },
        )
        v_codec = (in_v.codec_context.name or "").lower()
        copy_hevc = v_codec == "hevc" and cfg.get("accept_hevc") is True
        copy_video = v_codec == "h264" or copy_hevc
        fps = int(round(float(in_v.average_rate))) if in_v.average_rate else 20
        fps = max(10, min(30, fps))
        video_config = None
        if copy_video:
            video_config = (v_codec, in_v.codec_context.extradata)
            out_v = out.add_stream_from_template(in_v)
            if copy_hevc:
                out_v.codec_tag = "hvc1"
            out_w, out_h = in_v.width or 0, in_v.height or 0
        else:
            src_w = in_v.width or 1280
            src_h = in_v.height or 720
            if src_w > 1280:
                out_w = 1280
                out_h = (int(src_h * 1280 / src_w) // 2) * 2
            else:
                out_w, out_h = (src_w // 2) * 2, (src_h // 2) * 2
            out_v = out.add_stream("libx264", rate=fps)
            out_v.codec_context.time_base = VIDEO_TIME_BASE
            out_v.width = out_w
            out_v.height = out_h
            out_v.pix_fmt = "yuv420p"
            out_v.options = {
                "preset": "ultrafast",
                "tune": "zerolatency",
                "profile": "baseline",
                "g": str(fps),
                "forced-idr": "1",
                "threads": "4",
            }
        out_v.time_base = VIDEO_TIME_BASE

        out_a = None
        audio_config = None
        audio_status = None
        audio_time_base = AUDIO_TIME_BASE
        audio_type = aac_object_type(in_a.codec_context) if in_a is not None else None
        copy_audio = audio_type is not None
        if copy_audio:
            audio = in_a.codec_context
            audio_config = (audio.name, audio.extradata, audio.sample_rate)
            audio_status = "aac-copy"
            # Rescale input timestamps to exact samples before advancing the clock.
            audio_time_base = Fraction(1, audio.sample_rate)
            out_a = out.add_stream_from_template(in_a)
            out_a.codec_tag = "\0\0\0\0"
            out_a.time_base = audio_time_base
        elif in_a is not None:
            audio_status = f"{in_a.codec_context.name}->aac"
            out_a = out.add_stream("aac", rate=48000)
            out_a.layout = "mono"
            out_a.bit_rate = 64000

        out.start_encoding()
        codec_string = hevc_codec_string if copy_hevc else h264_codec_string
        codecs = codec_string(out_v.codec_context.extradata)
        if out_a is not None:
            codecs += f", mp4a.40.{audio_type or 2}"
        emit_status({
            "ready": True,
            "mime": f'video/mp4; codecs="{codecs}"',
            "video": f"{v_codec}-copy" if copy_video else f"{v_codec}->h264",
            "audio": audio_status,
            "width": out_w,
            "height": out_h,
        })

        clock = StreamClock(round(1 / (fps * VIDEO_TIME_BASE)), audio_time_base)
        reconnect = not cfg.get("test_file")
        delays = iter(RECONNECT_DELAYS)
        while inp is not None:
            mux_source(inp, out, out_v, out_a, copy_video, copy_audio, clock, reconnect)
            if not reconnect:
                break
            if clock.v_base is not None:
                delays = iter(RECONNECT_DELAYS)
            inp.close()
            inp = reopen_source(cfg, used_path, video_config, audio_config, delays)

        for encoder in ([out_v] if not copy_video else []) + ([out_a] if out_a is not None and not copy_audio else []):
            for packet in encoder.encode():
                out.mux(packet)
    finally:
        if inp is not None:
            inp.close()
        if out is not None:
            out.close()


def main():
    av.logging.set_level(av.logging.PANIC)
    raw = sys.stdin.readline()
    if not raw:
        emit_status({"ready": False, "error": "Thiếu cấu hình camera RTSP."})
        return 2
    try:
        cfg = json.loads(raw)
        stream_camera(cfg)
        return 0
    except BrokenPipeError:
        return 0
    except SourceError as err:
        emit_status({"ready": False, "error": str(err)})
        return 3
    except Exception as err:
        emit_status({"ready": False, "error": f"Không đọc được luồng camera ({type(err).__name__})."})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
