import hashlib
from io import BytesIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from cry_beats import LOCAL_SSLAM_NAME, sslam_hashes, verify_sslam
from run_source import fetch, prepare_sslam


class SourceModels(TestCase):
    def test_fetch_checks_before_replacing_and_reuses_valid_weights(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / 'movenet.tflite'
            path.write_bytes(b'old')
            expected = hashlib.sha256(b'weights').hexdigest()
            with patch('run_source.urlopen', return_value=BytesIO(b'bad')):
                with self.assertRaisesRegex(ValueError, 'SHA-256'):
                    fetch(path, 'https://example.invalid/model', expected)
            self.assertEqual(path.read_bytes(), b'old')
            with patch('run_source.urlopen', return_value=BytesIO(b'weights')) as urlopen:
                fetch(path, 'https://example.invalid/model', expected)
                fetch(path, 'https://example.invalid/model', expected)
                urlopen.assert_called_once()
            self.assertEqual(path.read_bytes(), b'weights')

    def test_local_manifest_is_required_and_cannot_replace_release_checksum(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp)
            local = directory / LOCAL_SSLAM_NAME
            local.write_bytes(b'xml')
            local.with_suffix('.bin').write_bytes(b'bin')
            with self.assertRaises(FileNotFoundError):
                verify_sslam(local)
            manifest = json.dumps(sslam_hashes(local))
            local.with_suffix('.json').write_text(manifest, encoding='utf-8')
            self.assertEqual(prepare_sslam(directory), local)
            local.with_suffix('.bin').write_bytes(b'tampered')
            with self.assertRaisesRegex(ValueError, 'Local SSLAM'):
                verify_sslam(local)

            release = directory / 'sslam-babycry-2s-int8.xml'
            release.write_bytes(b'xml')
            release.with_suffix('.bin').write_bytes(b'bin')
            release.with_suffix('.json').write_text(manifest, encoding='utf-8')
            with self.assertRaisesRegex(ValueError, '^SSLAM'):
                verify_sslam(release)
