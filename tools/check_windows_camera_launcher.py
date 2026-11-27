"""Run the shipped PowerShell launcher and verify both endpoints with its generated CA."""
import json
from pathlib import Path
import socket
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from urllib.parse import urlsplit
from urllib.request import urlopen

import psutil


def check(package):
    script = package / 'tools/windows/Start-CanhNoiLan.ps1'
    with TemporaryDirectory() as state, socket.socket() as probe:
        probe.bind(('127.0.0.1', 0))
        port = probe.getsockname()[1]
        probe.close()
        args = ['powershell.exe', '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File', str(script),
                '-State', state, '-Port', str(port)]
        prepared = json.loads(subprocess.check_output([*args, '-PrepareOnly', '-Json']))
        cert = Path(prepared['windowsCertificate']).read_bytes()
        trust = ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert(cert))
        process = psutil.Popen(args, stdout=subprocess.DEVNULL, creationflags=subprocess.CREATE_NO_WINDOW)
        try:
            end = time.monotonic() + 60
            local = f'http://127.0.0.1:{port}/api/config'
            while time.monotonic() < end:
                if process.poll() is not None:
                    raise RuntimeError('The Windows launcher exited')
                try:
                    with urlopen(local, timeout=1) as stream:
                        viewer = json.load(stream)
                        break
                except OSError:
                    time.sleep(.25)
            else:
                raise TimeoutError('PC viewer did not become ready')
            assert urlsplit(prepared['url']).hostname != '127.0.0.1'
            with urlopen(prepared['url'] + 'api/config', context=trust, timeout=5) as stream:
                lan = json.load(stream)
            assert viewer['localViewer'] and not lan['localViewer']
            assert all(not config['localFiles'] and all(config[k] for k in ('cry','beats','face','pose'))
                       for config in (viewer, lan))
            print('PASS: automatic LAN address, saved local identity, verified TLS, PC viewer and four models')
        finally:
            children = process.children(recursive=True) if process.poll() is None else []
            for child in reversed(children):
                try:
                    child.terminate()
                except psutil.NoSuchProcess:
                    pass
            if process.poll() is None:
                process.terminate()
            process.wait(timeout=15)


if __name__ == '__main__':
    check(Path(sys.argv[1]).resolve())
