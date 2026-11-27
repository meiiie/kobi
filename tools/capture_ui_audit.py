"""Capture baseline/after visual audit screenshots of KoBi Web UI in real Chrome across
desktop watch, desktop video mode, mobile 390x844, zoomed 150%, and night mode."""
import argparse
import os
from pathlib import Path
import secrets
import ssl
import subprocess
from tempfile import TemporaryDirectory

from playwright.sync_api import sync_playwright
from benchmark_live import browser_check

ROOT = Path(__file__).resolve().parents[1]


def capture(pkg: Path, out_dir: Path, check_dark: bool = False):
    out_dir.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        port = browser_check.local_port()
        base = f'http://127.0.0.1:{port}'
        env = {k: v for k, v in os.environ.items() if not k.startswith('BABY_')}
        env.update(PORT=str(port))
        srv = subprocess.Popen(
            [pkg / 'runtime/node.exe', 'server.mjs'],
            cwd=pkg, env=env, creationflags=subprocess.CREATE_NO_WINDOW,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        try:
            browser_check.wait_for_server(base, srv, None)
            browser = pw.chromium.launch(channel='chrome', args=[*browser_check.LOOPBACK_ARGS])
            # 1. Desktop 1280x800 (local video mode with seeded realistic journal events)
            ctx = browser.new_context(viewport={'width': 1280, 'height': 800})
            page = ctx.new_page()
            page.goto(base, wait_until='networkidle')
            page.evaluate("""() => {
              const now = Date.now();
              const rows = [
                { id: '1', at: now - 15000, kind: 'crySustained', position: 4.4, score: 0.43, source: 'inFrame', feedback: null },
                { id: '2', at: now - 75000, kind: 'faceLost', position: 12.1, score: null, feedback: null },
                { id: '3', at: now - 60000, kind: 'faceRecovered', position: 15.2, score: null, feedback: null },
                { id: '4', at: now - 180000, kind: 'motion', position: 2.0, score: null, feedback: 'correct' },
                { id: '5', at: now - 300000, kind: 'dim', position: null, score: null, feedback: null },
              ];
              localStorage.setItem('canh-noi-events-v1', JSON.stringify(rows));
            }""")
            page.reload(wait_until='networkidle')
            page.wait_for_timeout(400)
            page.screenshot(path=str(out_dir / 'desktop-video.png'), full_page=True)

            if check_dark:
                # Toggle night mode if button exists
                btn = page.locator('#theme-toggle')
                if btn.count() > 0:
                    btn.click()
                    page.wait_for_timeout(250)
                    page.screenshot(path=str(out_dir / 'desktop-night.png'), full_page=True)
                    # Open settings modal
                    sbtn = page.locator('#settings-btn')
                    if sbtn.count() > 0:
                        sbtn.click()
                        page.wait_for_timeout(200)
                        page.screenshot(path=str(out_dir / 'desktop-settings-night.png'), full_page=False)
                        page.keyboard.press('Escape')
                        page.wait_for_timeout(150)
                    # Open guide modal
                    guide = page.locator('#guide-btn')
                    if guide.count() > 0:
                        guide.click()
                        page.wait_for_timeout(200)
                        page.screenshot(path=str(out_dir / 'desktop-guide-night.png'), full_page=False)
                        page.keyboard.press('Escape')
                        page.wait_for_timeout(150)
                    btn.click()
                    page.wait_for_timeout(150)

            # 2. Zoomed 150% readability check (effective 853x533 viewport with deviceScaleFactor)
            ctx_z = browser.new_context(viewport={'width': 854, 'height': 600}, device_scale_factor=1.5)
            pz = ctx_z.new_page()
            pz.goto(base, wait_until='networkidle')
            pz.wait_for_timeout(300)
            pz.screenshot(path=str(out_dir / 'zoom-150.png'), full_page=True)
            ctx_z.close()

            # 3. Mobile 390x844
            ctx_m = browser.new_context(viewport={'width': 390, 'height': 844}, device_scale_factor=2)
            pm = ctx_m.new_page()
            pm.goto(base, wait_until='networkidle')
            pm.wait_for_timeout(300)
            pm.screenshot(path=str(out_dir / 'mobile-390.png'), full_page=True)
            ctx_m.close()

            # 4. Live playing sample video (akiyo-sideways.mp4) in night mode
            clip = ROOT / '.local/face-check/akiyo-sideways.mp4'
            if clip.exists():
                ctx_p = browser.new_context(viewport={'width': 1280, 'height': 800})
                pp = ctx_p.new_page()
                pp.goto(base, wait_until='networkidle')
                pp.locator('#theme-toggle').click()
                pp.locator('#file').set_input_files(str(clip))
                pp.wait_for_timeout(2400)
                pp.screenshot(path=str(out_dir / 'desktop-playing-night.png'), full_page=False)
                ctx_p.close()

            browser.close()
        finally:
            srv.terminate()
            srv.wait(timeout=10)
    print(f'Captured screenshots in {out_dir}')


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('pkg', type=Path)
    ap.add_argument('out', type=Path)
    ap.add_argument('--dark', action='store_true')
    args = ap.parse_args()
    capture(args.pkg.resolve(), args.out.resolve(), args.dark)
