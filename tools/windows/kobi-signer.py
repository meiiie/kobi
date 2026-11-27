"""Windows bridge between KoBi Setup and the bundled signing engine."""

import contextlib
import json
import sys
from pathlib import WindowsPath
from secrets import token_hex
from uuid import uuid4

import win32crypt
from ipaside_engine import developer, gsa, paths, provision, signing
from requests.exceptions import HTTPError


class ProtectedPath(WindowsPath):
    """Protect cached sessions and signing keys with the current Windows user."""

    def read_text(self, encoding="utf-8"):
        _, payload = win32crypt.CryptUnprotectData(self.read_bytes(), None, None, None, 1)
        return payload.decode(encoding)

    def write_text(self, data, encoding="utf-8"):
        payload = win32crypt.CryptProtectData(data.encode(encoding), "KoBi", None, None, None, 1)
        temporary = self.with_suffix("." + uuid4().hex + ".tmp")
        try:
            temporary.write_bytes(payload)
            temporary.replace(self)
        finally:
            temporary.unlink(missing_ok=True)
        return len(data)


def configure():
    paths.APP_NAME = r"Neko Core\KoBi\Signer"
    session_dir = paths.session_dir
    signing_dir = paths.signing_dir
    paths.session_dir = lambda: ProtectedPath(session_dir())
    paths.signing_dir = lambda account=None: ProtectedPath(signing_dir(account))
    gsa._trace = lambda *_: None


def authenticate():
    try:
        request = json.load(sys.stdin.buffer)
        with contextlib.redirect_stdout(sys.stderr):
            if request.get("code"):
                result = gsa.complete_2fa(request["email"], request["password"], request["code"])
            else:
                paths.pending_2fa_file().unlink(missing_ok=True)
                result = gsa.begin_login(request["email"], request["password"])
        if result.get("status") == "authenticated" and result.get("auth_token_acquired"):
            return "signed_in"
        if result.get("status") == "2fa_required":
            return "code_required"
    except Exception:
        # Apple and upstream exceptions may contain account details.
        pass
    return "failed"


def configure_certificate():
    identity = paths.data_dir() / "certificate-machine"
    if not identity.exists():
        try:
            with identity.open("x", encoding="ascii") as stream:
                stream.write(uuid4().hex)
        except FileExistsError:
            pass
    provision.CERTIFICATE_MACHINE_NAME = "KoBi " + identity.read_text(encoding="ascii")[:12]
    # The engine writes the password to the protected bundle JSON for this run.
    password = token_hex(32)
    build_p12 = signing.build_p12
    signing.P12_PASSWORD = password
    signing.build_p12 = lambda certificate, key: build_p12(certificate, key, password)


class InstallRejected(Exception):
    pass


def run_install(engine_main, options):
    if not gsa.status().get("has_auth_token"):
        print(json.dumps({"status": "reauthentication_required"}))
        return 1
    session = gsa.load_session()
    request = developer._request

    def request_for_install(endpoint, *args, **kwargs):
        try:
            return request(endpoint, *args, **kwargs)
        except developer.DeveloperServicesError as error:
            if endpoint == "ios/submitDevelopmentCSR.action" and provision._is_certificate_limit(error):
                raise InstallRejected("certificate_limit") from None
            raise
        except HTTPError as error:
            response = error.response
            if response is not None and response.status_code == 401 and (response.url or "").startswith(developer._BASE):
                raise InstallRejected("reauthentication_required") from None
            raise

    developer._request = request_for_install
    try:
        return engine_main(["sideload", *options])
    except InstallRejected as error:
        status = str(error)
        if status == "reauthentication_required":
            account = paths.account_file(session["email"])
            if account.exists():
                data = json.loads(account.read_text())
                if data.get("auth_token") == session["auth_token"]:
                    data.pop("auth_token", None)
                    data.pop("auth_token_expiry", None)
                    account.write_text(json.dumps(data))
        print(json.dumps({"status": status}))
        return 1
    finally:
        developer._request = request


def main():
    configure()
    command, *options = sys.argv[1:]
    if command == "authenticate":
        sys.stdout.write(json.dumps({"status": authenticate()}))
        return 0
    if command == "cancel-authentication":
        paths.pending_2fa_file().unlink(missing_ok=True)
        return 0
    from ipaside_engine.__main__ import main as engine_main
    if command == "sideload":
        configure_certificate()
        return run_install(engine_main, options)
    return engine_main([command, *options])


if __name__ == "__main__":
    raise SystemExit(main())
