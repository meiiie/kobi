"""Local-first RTSP (IP camera) to fragmented MP4 (H.264 + AAC) bridge using PyAV.
Reads camera credentials as a single JSON line from stdin (never CLI argv) and writes
live fragmented MP4 bytes to stdout for KoBi's loopback PC Hub viewer."""
import ipaddress
import json
import sys
from urllib.parse import quote

import av

DEFAULT_PATHS = (
    "/h264/ch1/main/av_stream",
    "/Streaming/Channels/101",
    "/h264_stream",
    "/ch1/main",
    "/",
)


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
        raise ValueError("Chỉ hỗ trợ địa chỉ IPv4 mạng nội bộ (192.168.x.x / 10.x / 172.16-31.x).")
    port = int(cfg.get("port") or 554)
    if not (1 <= port <= 65535):
        raise ValueError("Cổng RTSP không hợp lệ.")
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
        "analyzeduration": "1500000",
        "probesize": "1000000",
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
                raise PermissionError("Sai tài khoản hoặc mã xác thực (Verification Code) của camera.")
    raise RuntimeError(f"Không mở được luồng RTSP ({type(last_err).__name__ if last_err else 'timeout'}).")


def stream_camera(cfg: dict):
    inp, used_path = open_source(cfg)
    try:
        in_v = inp.streams.video[0]
        in_a = inp.streams.audio[0] if inp.streams.audio else None
        in_v.thread_type = "AUTO"

        out = av.open(
            PipeWriter(sys.stdout.buffer),
            mode="w",
            format="mp4",
            options={
                "movflags": "frag_keyframe+empty_moov+default_base_moof+omit_tfhd_offset",
                "frag_duration": "250000",
                "flush_packets": "1",
            },
        )
        v_codec = (in_v.codec_context.name or "").lower()
        copy_video = v_codec == "h264"
        if copy_video:
            out_v = out.add_stream_from_template(in_v)
            out_w, out_h = in_v.width or 0, in_v.height or 0
        else:
            src_w = in_v.width or 1280
            src_h = in_v.height or 720
            if src_w > 1280:
                out_w = 1280
                out_h = (int(src_h * 1280 / src_w) // 2) * 2
            else:
                out_w, out_h = (src_w // 2) * 2, (src_h // 2) * 2
            fps = int(round(float(in_v.average_rate))) if in_v.average_rate else 20
            fps = max(10, min(30, fps))
            out_v = out.add_stream("libx264", rate=fps)
            out_v.width = out_w
            out_v.height = out_h
            out_v.pix_fmt = "yuv420p"
            out_v.options = {
                "preset": "ultrafast",
                "tune": "zerolatency",
                "profile": "baseline",
                "g": str(fps),
            }

        out_a = None
        resampler = None
        if in_a is not None:
            out_a = out.add_stream("aac", rate=48000)
            out_a.layout = "mono"
            out_a.bit_rate = 64000
            resampler = av.AudioResampler(format="fltp", layout="mono", rate=48000)

        emit_status({
            "ready": True,
            "path": used_path,
            "video": "h264-copy" if copy_video else f"{v_codec}->h264",
            "audio": f"{in_a.codec_context.name}->aac" if in_a else None,
            "width": out_w,
            "height": out_h,
        })

        v_base = None
        last_v_dts = -1
        v_frame_idx = 0
        a_pts = 0
        started = False
        streams = [in_v] + ([in_a] if in_a else [])

        for packet in inp.demux(streams):
            if packet.dts is None and packet.pts is None:
                continue
            if packet.stream == in_v:
                if copy_video:
                    if not started:
                        if not packet.is_keyframe:
                            continue
                        started = True
                        v_base = packet.dts if packet.dts is not None else packet.pts
                    dts = (packet.dts if packet.dts is not None else packet.pts) - v_base
                    pts = (packet.pts if packet.pts is not None else packet.dts) - v_base
                    if dts <= last_v_dts:
                        dts = last_v_dts + 1
                    if pts < dts:
                        pts = dts
                    last_v_dts = dts
                    packet.dts = dts
                    packet.pts = pts
                    packet.stream = out_v
                    out.mux(packet)
                else:
                    for frame in packet.decode():
                        started = True
                        if frame.width != out_v.width or frame.height != out_v.height:
                            frame = frame.reformat(width=out_v.width, height=out_v.height, format="yuv420p")
                        frame.pts = v_frame_idx
                        v_frame_idx += 1
                        for out_pkt in out_v.encode(frame):
                            out.mux(out_pkt)
            elif packet.stream == in_a and out_a is not None and started:
                try:
                    frames = packet.decode()
                except av.error.InvalidDataError:
                    continue
                for frame in frames:
                    for resampled in resampler.resample(frame):
                        resampled.pts = a_pts
                        a_pts += resampled.samples
                        for out_pkt in out_a.encode(resampled):
                            out.mux(out_pkt)

        out.close()
    finally:
        inp.close()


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
    except PermissionError as err:
        emit_status({"ready": False, "error": str(err)})
        return 3
    except Exception as err:
        emit_status({"ready": False, "error": str(err)})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
