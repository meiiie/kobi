"""Verify Windows setup paths without a connected phone or a real IPA."""
import argparse
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import plistlib
import socket
import ssl
import struct
import subprocess
from tempfile import TemporaryDirectory
import time
from urllib.request import urlopen
from xml.etree import ElementTree
from zipfile import ZipFile

from cryptography import x509
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.serialization import pkcs12


ROOT = Path(__file__).resolve().parents[1]
WINDOWS_PS = Path(os.environ["WINDIR"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
FLAGS = subprocess.CREATE_NO_WINDOW


def shell(script, *arguments, succeeds=True):
    result = subprocess.run([WINDOWS_PS, "-NoProfile", "-File", script, *arguments],
                            capture_output=True, text=True, check=False, creationflags=FLAGS, timeout=45)
    if succeeds:
        assert result.returncode == 0, (result.stdout, result.stderr)
    else:
        assert result.returncode == 1, (result.stdout, result.stderr)
    return json.loads(result.stdout)


def private_state_for_fixture(path):
    command = (
        "Add-Type -AssemblyName System.Security; "
        "$data=[Convert]::FromBase64String([IO.File]::ReadAllText($env:CANH_NOI_TEST_STATE)); "
        "[Console]::Write([Text.Encoding]::UTF8.GetString("
        "[Security.Cryptography.ProtectedData]::Unprotect($data,$null,'CurrentUser')))"
    )
    env = dict(os.environ, CANH_NOI_TEST_STATE=str(path))
    result = subprocess.run([WINDOWS_PS, "-NoProfile", "-Command", command],
                            env=env, capture_output=True, check=True, creationflags=FLAGS, timeout=10)
    return json.loads(result.stdout)


def port_number():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def smoke_tls(project, node, authority, identity, leaf):
    port = port_number()
    attrs = {
        "BABY_TEST_PORT": str(port), "BABY_TEST_PFX": leaf["pfx"], "BABY_TEST_PW": leaf["password"],
        "BABY_TEST_SOURCE": identity["sourceKey"], "BABY_TEST_WATCH": identity["watchKey"],
    }
    code = """import {makeServer} from './server.mjs';
const e = process.env;
const tls = {pfx: Buffer.from(e.BABY_TEST_PFX, 'base64'), passphrase: e.BABY_TEST_PW};
const tokens = {source:e.BABY_TEST_SOURCE, watch:e.BABY_TEST_WATCH};
makeServer({tls, tokens}).listen(+e.BABY_TEST_PORT, '127.0.0.1');"""
    pem = authority.public_bytes(serialization.Encoding.PEM).decode()
    context = ssl.create_default_context(cadata=pem)
    with subprocess.Popen([node, "--input-type=module", "-e", code], cwd=project, creationflags=FLAGS,
                          env=dict(os.environ, **attrs)) as server:
        try:
            for attempt in range(40):
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.5) as transport:
                        with context.wrap_socket(transport, server_hostname=leaf["ip"]) as channel:
                            channel.sendall(
                                f"GET /api/config HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n\r\n".encode()
                            )
                            with channel.makefile("rb") as response:
                                headers, body = response.read().split(b"\r\n\r\n", maxsplit=1)
                                assert headers.startswith(b"HTTP/1.1 200")
                                if b"Transfer-Encoding: chunked" in headers:
                                    body = body.split(b"\r\n")[1]
                                config = json.loads(body)
                                assert all(config[k] is False for k in ("localFiles", "localViewer", "cry", "pose", "beats", "face"))
                    return
                except (ConnectionRefusedError, TimeoutError):
                    if server.poll() is not None or attempt == 39:
                        raise
                    time.sleep(0.1)
        finally:
            server.terminate()
            server.wait(timeout=5)


def profile_tests(project, node, folder):
    script = project / "tools/windows/Start-CanhNoiLan.ps1"
    state = folder / "state"

    def prepare(ip):
        result = shell(script, "-PrepareOnly", "-Json", "-State", str(state), "-Ip", ip)
        assert set(result) == {"state", "url", "profile", "windowsCertificate", "root", "expires"}
        assert result["state"] == "prepared"
        profile = Path(result["profile"]).read_bytes()
        assert Path(result["windowsCertificate"]).read_bytes() == plistlib.loads(profile)["PayloadContent"][0]["PayloadContent"]
        return profile

    cert_profile = prepare("192.168.50.20")
    leaf_file = state / "leaf.dpapi"
    before = leaf_file.read_bytes()
    assert prepare("192.168.50.20") == cert_profile and leaf_file.read_bytes() == before
    assert prepare("192.168.50.21") == cert_profile and leaf_file.read_bytes() != before
    root_data = plistlib.loads(cert_profile)["PayloadContent"]
    assert len(root_data) == 1 and root_data[0]["PayloadType"] == "com.apple.security.root"
    authority = x509.load_der_x509_certificate(root_data[0]["PayloadContent"])
    assert authority.extensions.get_extension_for_class(x509.BasicConstraints).value.ca
    leaf = private_state_for_fixture(leaf_file)
    from base64 import b64decode
    _, certificate, _ = pkcs12.load_key_and_certificates(b64decode(leaf["pfx"]), leaf["password"].encode())
    assert certificate.issuer == authority.subject
    names = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert names.get_values_for_type(x509.IPAddress) == [ipaddress.ip_address("192.168.50.21")]
    identity = private_state_for_fixture(state / "identity.dpapi")
    assert len(identity["sourceKey"]) == 43 and identity["sourceKey"] != identity["watchKey"]
    smoke_tls(project, node, authority, identity, leaf)
    bad = shell(script, "-PrepareOnly", "-Json", "-State", str(state), "-Ip", "1.1.1.1", succeeds=False)
    assert bad["state"] == "blocked"
    print("PASS stable root profile, DPAPI state, renewed IP SAN and verified HTTPS PFX")


def ipa_fixture(ipa, platform="iPhoneOS"):
    prefix = "Payload/CanhNoi.app/"
    app = {
        "CFBundleIdentifier": "local.canhnoi.monitor", "CFBundleExecutable": "CanhNoi",
        "CFBundleSupportedPlatforms": [platform], "CFBundleShortVersionString": "0.1.0", "CFBundleVersion": "1",
    }
    with ZipFile(ipa, "w") as archive:
        archive.writestr(prefix + "Info.plist", plistlib.dumps(app))
        archive.writestr(prefix + "CanhNoi", struct.pack("<8I", 0xFEEDFACF, 0x100000C, 0, 2, 0, 0, 0, 0))
    checksum = hashlib.sha256(ipa.read_bytes()).hexdigest()
    Path(str(ipa) + ".sha256").write_text(f"{checksum}  {ipa.name}\n", encoding="ascii")


def ipa_tests(project, folder):
    script = project / "tools/windows/Test-CanhNoiIpa.ps1"
    ipa = folder / "CanhNoi.ipa"
    ipa_fixture(ipa)
    check = shell(script, "-Ipa", str(ipa), "-Json")
    assert check["state"] == "ready_for_signing" and check["build"] == "1"
    with ipa.open("ab") as stream:
        stream.write(b"modified fixture")
    check = shell(script, "-Ipa", str(ipa), "-Json", succeeds=False)
    assert "SHA-256" in check["reason"]
    ipa_fixture(ipa, platform="iPhoneSimulator")
    check = shell(script, "-Ipa", str(ipa), "-Json", succeeds=False)
    assert "device build" in check["reason"]
    print("PASS IPA structure/checksum checks with a synthetic package and two rejection cases")


def video_smoke(project, node):
    port = port_number()
    env = {name: value for name, value in os.environ.items() if not name.startswith("BABY_")}
    env["PORT"] = str(port)
    with subprocess.Popen([node, "server.mjs"], cwd=project, env=env, creationflags=FLAGS) as server:
        try:
            for attempt in range(40):
                try:
                    with urlopen(f"http://127.0.0.1:{port}/manifest.webmanifest", timeout=1) as response:
                        manifest = json.load(response)
                        assert manifest["display"] == "standalone" and manifest["name"] == "KoBi"
                    with urlopen(f"http://127.0.0.1:{port}/app-icon-192.png", timeout=1) as response:
                        assert response.headers["Content-Type"] == "image/png"
                        assert response.read(8) == b"\x89PNG\r\n\x1a\n"
                    print("PASS packaged Node serves the standalone web app manifest and icon")
                    return
                except OSError:
                    if server.poll() is not None or attempt == 39:
                        raise
                    time.sleep(0.1)
        finally:
            server.terminate()
            server.wait(timeout=5)


def signer_tests(project, folder):
    runtime = project / "runtime/signer"
    python = runtime / "python/python.exe"
    bridge = project / "tools/windows/kobi-signer.py"
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith("IPASIDE_")}
    env["LOCALAPPDATA"] = str(folder / "fake-profile")
    assert all((runtime / name).is_file() for name in ("LICENSE.iPASide", "LICENSE.zsign"))
    assert not any(project.rglob("iPASide.exe"))

    def run(*arguments):
        return subprocess.run([python, "-I", "-B", *arguments], env=env, check=True,
                              capture_output=True, text=True, creationflags=FLAGS, timeout=25).stdout

    assert json.loads(run(bridge, "version", "--json")) == {"version": "1.2.17"}
    assert json.loads(run(bridge, "login", "--status", "--json"))["authenticated"] is False
    # Use the actual engine cache and DPAPI, while stubbing only the Apple requests.
    fixture = """
import contextlib
import io
import json
import runpy
import sys
from ipaside_engine import developer, gsa, paths
from requests import HTTPError, Response

bridge = runpy.run_path(sys.argv[1])
bridge["configure"]()
email = "fixture@example.invalid"
password = "fixture-password"

def begin(address, secret):
    assert (address, secret) == (email, password)
    gsa._save_pending(email, "fixture-id", "pending-fixture-token", "trusteddevice")
    return {"status": "2fa_required"}

def complete(address, secret, code):
    assert (address, secret) == (email, password)
    if code != "123456":
        raise gsa.GsaError("fixture-only: invalid verification code")
    assert gsa._load_pending()["idms"] == "pending-fixture-token"
    gsa._save_account(email, {"adsid": "fixture-id"}, {"token": "account-fixture-token"})
    gsa._clear_pending()
    return {"status": "authenticated", "auth_token_acquired": True}

def submit(code):
    request = json.dumps({"email": email, "password": password, "code": code})
    sys.stdin = io.TextIOWrapper(io.BytesIO(request.encode()))
    return bridge["authenticate"]()

gsa.begin_login = begin
gsa.complete_2fa = complete
assert submit("") == "code_required"
assert b"pending-fixture-token" not in paths.pending_2fa_file().read_bytes()
assert submit("654321") == "failed"
assert submit("123456") == "signed_in"
assert not paths.pending_2fa_file().exists()
assert b"account-fixture-token" not in paths.account_file(email).read_bytes()
assert len(gsa.list_accounts()) == 1

def install_error(error, endpoint):
    def reject(*_args, **_kwargs):
        raise error
    developer._request = reject
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        assert bridge["run_install"](lambda _: developer._request(endpoint), []) == 1
    return json.loads(output.getvalue())["status"]

assert install_error(developer.DeveloperServicesError("7460: Already have a current certificate"),
                     "ios/submitDevelopmentCSR.action") == "certificate_limit"
assert gsa.status()["has_auth_token"]
response = Response()
response.status_code = 401
response.url = "https://example.invalid/anisette"
try:
    install_error(HTTPError(response=response), "listTeams.action")
except HTTPError:
    pass
else:
    raise AssertionError("An outside service must not clear the Apple session")
assert gsa.status()["has_auth_token"]
response.url = developer._BASE + "listTeams.action"
assert install_error(HTTPError(response=response), "listTeams.action") == "reauthentication_required"
assert not gsa.status()["has_auth_token"]
gsa._save_account(email, {"adsid": "fixture-id"}, {"token": "account-fixture-token"})

certificate = paths.signing_dir() / "certificate.json"
certificate.write_text("fixture-key")
assert b"fixture-key" not in certificate.read_bytes()
assert certificate.read_text() == "fixture-key"
assert not (paths.data_dir().parent.parent.parent / "iPASide").exists()
"""
    run("-c", fixture, bridge)
    assert json.loads(run(bridge, "login", "--status", "--json"))["has_auth_token"] is True
    run(bridge, "login", "--logout", "--json")
    assert json.loads(run(bridge, "login", "--status", "--json"))["authenticated"] is False
    print("PASS bundled signer, simulated Apple sign-in/2FA, protected storage and sign-out")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="canh-noi-install-test-") as work:
        folder = Path(work)
        if args.archive:
            with ZipFile(args.archive) as archive:
                assert archive.testzip() is None
                assert all(name.startswith("KoBi-Setup/") and ".." not in Path(name).parts for name in archive.namelist())
                archive.extractall(folder)
            project = folder / "KoBi-Setup"
            node = project / "runtime/node.exe"
            assert hashlib.sha256(node.read_bytes()).hexdigest() == "86fc4785327db5f5c7558dc6156c543b433c313e813a222e088086222ab4afa6"
            assert (project / "KoBiSetup.exe").read_bytes().startswith(b"MZ")
            config = ElementTree.parse(project / "KoBiSetup.exe.config")
            mode = config.find("./System.Windows.Forms.ApplicationConfigurationSection/add[@key='DpiAwareness']")
            assert mode is not None and mode.get("value") == "PerMonitorV2", "Ship the WinForms DPI configuration next to KoBiSetup.exe."
            signer_tests(project, folder)
            bundled_ipa = project / "ios-package/KoBi.ipa"
            if bundled_ipa.is_file():
                signed_input = shell(project / "tools/windows/Test-CanhNoiIpa.ps1", "-Ipa", str(bundled_ipa), "-Json")
                assert signed_input["state"] == "ready_for_signing"
                print("PASS bundled iPhone IPA passes Windows preflight")
            video_smoke(project, node)
        else:
            project, node = ROOT, "node"
        profile_tests(project, node, folder)
        ipa_tests(project, folder)


if __name__ == "__main__":
    main()
