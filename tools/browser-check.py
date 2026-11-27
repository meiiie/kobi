"""Exercise local video playback and the authenticated WebRTC capture path in Chrome."""
import argparse
from datetime import datetime, timedelta, timezone
import os
from pathlib import Path
import secrets
import socket
import ssl
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[1]
LOOPBACK_ARGS = ["--disable-features=WebRtcHideLocalIpsWithMdns"]


def local_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def wait_for_server(base, server, context=None):
    for _ in range(50):
        if server.poll() is not None:
            raise RuntimeError("The local server exited before the test.")
        try:
            with urlopen(base + "/api/config", timeout=0.3, context=context) as response:
                if response.status == 200:
                    return
        except OSError:
            time.sleep(0.1)
    raise RuntimeError("The local server did not start.")


def exercise(base, screenshots, movie, with_audio, with_pose, with_beats=False, faces=None):
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome")
        page = browser.new_page(viewport={"width": 1440, "height": 1000})
        errors, scores, poses, beats = [], [], [], []
        face_counts = []
        page.on("pageerror", lambda error: errors.append(str(error)))

        def measure(response):
            if response.url.endswith("/api/file-audio") and response.ok:
                scores.append(response.json()["score"])
            if response.url.endswith("/api/file-beats") and response.ok:
                beats.append(response.json()["score"])
            if response.url.endswith("/api/file-pose") and response.ok:
                poses.append(response.json()["points"])
            if response.url.endswith("/api/file-face") and response.ok:
                face_counts.append(len(response.json()["boxes"]))

        page.on("response", measure)
        page.goto(base)
        state = page.locator("#state")
        expect(page.locator("#choose-file")).to_be_visible()
        expect(state).to_have_attribute("data-state", "idle")
        if movie:
            start = time.monotonic()
            page.locator("#file").set_input_files(movie)
            expect(state).to_have_text("Đang phát", timeout=10000)
            duration = page.locator("#video").evaluate("v => v.duration")
            if with_pose:
                expect(page.locator("#pose")).to_have_attribute("aria-pressed", "true")
            page.locator("#file-pause").click()
            expect(state).to_have_text("Tạm dừng")
            position = page.locator("#video").evaluate("v => v.currentTime")
            page.locator("#review summary").click()
            page.locator("#observation").select_option("side")
            page.locator("#mark-observation").click()
            expect(page.locator("#events b").filter(has_text="Nằm nghiêng")).to_have_count(1)
            with page.expect_download() as download:
                page.locator("#export-marks").click()
            import json
            observed = [e for e in json.loads(Path(download.value.path()).read_text(encoding="utf-8"))["events"]
                        if e["source"] == "observer"]
            assert len(observed) == 1 and observed[0]["kind"] == "side" and abs(observed[0]["seconds"] - position) < .002
            page.wait_for_timeout(2850)
            assert abs(page.locator("#video").evaluate("v => v.currentTime") - position) < .05
            expect(page.locator("#events b").filter(has_text="Mất hình")).to_have_count(0)
            page.locator("#file-pause").click()
            expect(state).to_have_text("Đang phát")
            if faces == 0:
                expect(page.locator("#face-quality")).to_have_text("Chưa tìm thấy khuôn mặt", timeout=7000)
            elif faces == 1:
                expect(page.locator("#pose-overlay")).to_be_visible(timeout=7000)
            elif faces is not None and faces > 1:
                expect(page.locator("#face-quality")).to_have_text("Có nhiều khuôn mặt", timeout=7000)
            if screenshots:
                screenshots.mkdir(parents=True, exist_ok=True)
                page.screenshot(path=screenshots / "playback.png")
            expect(state).to_have_text("Đã phát hết", timeout=int((duration + 12) * 1000))
            elapsed = time.monotonic() - start
            assert elapsed >= duration + 2.5, (elapsed, duration)
            assert int(page.locator("#frames").text_content().replace(".", "")) > 0
            if with_audio:
                assert scores and all(0 <= s <= 1 for s in scores), scores
            if with_pose:
                assert poses and all(len(joints) == 17 for joints in poses)
            if with_beats:
                assert beats and all(0 <= s <= 1 for s in beats), beats
                print("BEATs", len(beats), "scores, maximum", max(beats))
            if faces is not None:
                hits = face_counts.count(faces)
                assert hits >= 2 and hits >= len(face_counts) / 2, (faces, face_counts)
                print("Face counts", dict((i, face_counts.count(i)) for i in sorted(set(face_counts))))
            print(f"PASS file at 1x, {duration:.2f}s, {len(scores)} audio results, {len(poses)} poses; pause/resume and EOF")
            print("events", ascii(page.locator("#events b").all_text_contents()))
            page.locator("#file").set_input_files(movie)
            expect(state).to_have_text("Đang phát")
            if faces == 2:
                expect(page.locator("#face-quality")).to_have_text("Có nhiều khuôn mặt")
                page.locator("#roi").click()
                view = page.locator("#video").evaluate("""v => {
                    const r=v.getBoundingClientRect(), s=Math.min(r.width/v.videoWidth,r.height/v.videoHeight);
                    const w=s*v.videoWidth, h=s*v.videoHeight;
                    return [r.x+(r.width-w)/2,r.y+(r.height-h)/2,w,h];
                }""")
                x, y, w, h = view
                page.mouse.move(x + .005*w, y + .015*h)
                page.mouse.down()
                page.mouse.move(x + .495*w, y + .985*h, steps=4)
                page.mouse.up()
                expect(page.locator("#region")).to_be_visible()
                # Blue box pixels must land inside the chosen half of the original video.
                page.wait_for_function("""() => {
                  const c=document.querySelector('#pose-overlay');
                  if(c.hidden) return false;
                  const d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
                  let left=0, right=0;
                  for(let i=0;i<d.length;i+=4) {
                    if(d[i]===68 && d[i+1]===172 && d[i+2]===255 && d[i+3]>160) {
                      if((i/4)%c.width<c.width/2) left++; else right++;
                    }
                  }
                  return left>15 && right===0;
                }""", timeout=6000)
                print("PASS selected one face inside left half of a two-face recording")
            page.locator("#disconnect").click()
            expect(state).to_have_attribute("data-state", "idle")
            expect(page.locator("#pose-overlay")).to_be_hidden()
        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not errors, errors
        browser.close()


def certificate(directory, address="127.0.0.1"):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    from ipaddress import ip_address

    key = ec.generate_private_key(ec.SECP256R1())
    identity = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "canh-noi-test")])
    now = datetime.now(timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(identity).issuer_name(identity)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(hours=1))
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address(address))]), critical=False)
            .sign(key, hashes.SHA256()))
    cert_path = directory / "cert.pem"
    key_path = directory / "key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return cert_path, key_path


def exercise_lan(python, model):
    import sys

    with TemporaryDirectory(prefix="canh-noi-test-") as tmp:
        cert, key = certificate(Path(tmp))
        port = local_port()
        base = f"https://127.0.0.1:{port}"
        source_key, watch_key = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        env = dict(os.environ, BABY_TEST_CERT=str(cert), BABY_TEST_KEY=str(key), BABY_TEST_PORT=str(port),
                   BABY_TEST_SOURCE=source_key, BABY_TEST_WATCH=watch_key,
                   BABY_TEST_MODEL=str(model.resolve()) if model else "", BABY_TEST_PY=python or sys.executable)
        command = """
import { readFileSync } from 'node:fs';
import { makeServer } from './server.mjs';
import { CryClassifier } from './lib/cry-classifier.mjs';
const e = process.env;
const tls = { cert: readFileSync(e.BABY_TEST_CERT), key: readFileSync(e.BABY_TEST_KEY) };
const tokens = { source: e.BABY_TEST_SOURCE, watch: e.BABY_TEST_WATCH };
const classifier = e.BABY_TEST_MODEL ? new CryClassifier(e.BABY_TEST_PY, e.BABY_TEST_MODEL) : null;
makeServer({ tls, tokens, classifier }).listen(+e.BABY_TEST_PORT, '127.0.0.1');
"""
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        with subprocess.Popen(["node", "--input-type=module", "-e", command], cwd=ROOT, env=env,
                              creationflags=flags) as server:
            try:
                wait_for_server(base, server, ssl.create_default_context(cafile=str(cert)))
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(
                        channel="chrome",
                        args=[*LOOPBACK_ARGS, "--use-fake-device-for-media-stream", "--use-fake-ui-for-media-stream"],
                    )
                    # Fixture keys stay outside the system trust store.
                    context = browser.new_context(ignore_https_errors=True)
                    viewer = context.new_page()
                    sender = context.new_page()
                    viewer.goto(base)
                    viewer.locator("#key").fill(source_key)
                    viewer.locator("#connect").click()
                    expect(viewer.locator("#problem")).to_have_text("Khóa truy cập không hợp lệ.")
                    viewer.locator("#key").fill(watch_key)
                    viewer.locator("#connect").click()
                    expect(viewer.locator("#state")).to_have_attribute("data-state", "waiting")
                    sender.goto(base + "/capture")
                    sender.locator("#microphone").check()
                    sender.locator("#key").fill(source_key)
                    sender.locator("#connect").click()
                    viewer.bring_to_front()
                    try:
                        expect(viewer.locator("#state")).to_have_attribute("data-state", "live", timeout=18000)
                    except AssertionError as error:
                        profiles = [(p.locator("#transport").text_content(), p.locator("#problem").text_content(),
                                     p.evaluate("() => [document.visibilityState, document.querySelector('video').videoWidth]"))
                                    for p in [viewer, sender]]
                        raise AssertionError(f"Media diagnostics: {profiles}") from error
                    expect(viewer.locator("#mute")).to_be_enabled()
                    print("PASS distinct browser roles over HTTPS, wrong-role key denial, synthetic camera and mic")
                    if model:
                        try:
                            with viewer.expect_response(lambda r: r.url.endswith("/api/cry"), timeout=10000) as scoring:
                                expect(viewer.locator("#analyze-audio")).to_have_attribute("aria-pressed", "true")
                        except Exception as error:
                            raise AssertionError("Audio diagnostics: " + viewer.locator("#problem").text_content()) from error
                        assert scoring.value.status == 200, (scoring.value.status, scoring.value.json())
                        assert 0 <= scoring.value.json()["score"] <= 1
                        assert len(scoring.value.request.post_data_buffer) == 31200
                        viewer.locator("#analyze-audio").click()
                        print("PASS real YAMNet inference on the synthetic WebRTC audio track")
                    sender.locator("#disconnect").click()
                    viewer.bring_to_front()
                    expect(viewer.locator("#state")).to_have_attribute("data-state", "unavailable", timeout=7500)
                    sender.locator("#key").fill(source_key)
                    sender.locator("#connect").click()
                    viewer.bring_to_front()
                    expect(viewer.locator("#state")).to_have_attribute("data-state", "live", timeout=15000)
                    expect(viewer.locator("#events b").filter(has_text="Hình đã trở lại")).to_have_count(1)
                    browser.close()
                    print("PASS source disconnect and recovery across independently authenticated peers")
            finally:
                server.terminate()
                server.wait(timeout=5)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--screenshots", type=Path)
    parser.add_argument("--https", action="store_true")
    parser.add_argument("--python")
    parser.add_argument("--model", type=Path)
    parser.add_argument("--video", type=Path)
    parser.add_argument("--pose-model", type=Path)
    parser.add_argument("--beats-model", type=Path)
    parser.add_argument("--face-model", type=Path)
    parser.add_argument("--expect-faces", type=int, help="Face count in a recording with known, stable content")
    parser.add_argument("--base", help="Running packaged loopback KoBi")
    args = parser.parse_args()
    if args.base:
        exercise(args.base, args.screenshots, args.video, bool(args.model), bool(args.pose_model), bool(args.beats_model), args.expect_faces)
        return
    port = local_port()
    base = f"http://127.0.0.1:{port}"
    env = {key: value for key, value in os.environ.items() if not key.startswith("BABY_")}
    env["PORT"] = str(port)
    if args.model:
        import sys
        env.update(BABY_CRY_PY=args.python or sys.executable, BABY_CRY_MODEL=str(args.model.resolve()))
    if args.pose_model:
        env["BABY_POSE_MODEL"] = str(args.pose_model.resolve())
    if args.face_model:
        env["BABY_FACE_MODEL"] = str(args.face_model.resolve())
    if args.beats_model:
        env["BABY_BEATS_MODEL"] = str(args.beats_model.resolve())
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with subprocess.Popen(["node", "server.mjs"], cwd=ROOT, env=env, creationflags=flags) as server:
        try:
            wait_for_server(base, server)
            exercise(base, args.screenshots, args.video, bool(args.model), bool(args.pose_model), bool(args.beats_model), args.expect_faces)
        finally:
            server.terminate()
            server.wait(timeout=5)
    if args.https:
        exercise_lan(args.python, args.model)


if __name__ == "__main__":
    main()
