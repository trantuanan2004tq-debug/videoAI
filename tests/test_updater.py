import hashlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import Mock, patch

import app as app_mod
import updater


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class _FakeResponse:
    def __init__(self, data: bytes):
        self._buf = io.BytesIO(data)
        self.headers = {'Content-Length': str(len(data))}

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class UpdaterTests(unittest.TestCase):
    def test_version_comparison_handles_multi_digit_segments(self):
        self.assertEqual(updater.parse_version('v2.0.10'), (2, 0, 10))
        self.assertTrue(updater._version_gt('2.0.10', '2.0.2'))
        self.assertFalse(updater._version_gt('2.0.1', '2.0.1'))
        self.assertFalse(updater._version_gt('2.0', '2.0.0'))

    def test_check_for_update_selects_patch_or_installer(self):
        manifest = {
            'app_version': '2.0.2',
            'runtime_version': '2',
            'notes': 'Fix subtitle spacing',
            'patch': {
                'url': 'https://github.com/trantuanan2004tq-debug/videoAI/releases/download/v2.0.2/app_patch.zip',
                'sha256': 'a' * 64,
                'size': 20480,
            },
            'installer': {
                'url': 'https://github.com/trantuanan2004tq-debug/videoAI/releases/download/v2.0.2/DoRaStudio_Setup_2.0_x64.exe',
                'sha256': 'b' * 64,
                'size': 500_000_000,
            },
        }
        with patch('updater.fetch_manifest', return_value=manifest):
            patch_info = updater.check_for_update(current_version='2.0.1', current_runtime='2')
            self.assertIsNotNone(patch_info)
            self.assertEqual(patch_info.mode, 'patch')
            self.assertEqual(patch_info.new_version, '2.0.2')

            installer_info = updater.check_for_update(current_version='2.0.1', current_runtime='1')
            self.assertIsNotNone(installer_info)
            self.assertEqual(installer_info.mode, 'installer')

            up_to_date = updater.check_for_update(current_version='2.0.2', current_runtime='2')
            self.assertIsNone(up_to_date)

    def test_rejects_untrusted_or_insecure_urls(self):
        for bad in ('http://github.com/a/b', 'https://evil.example.com/patch.zip', 'file:///etc/passwd'):
            with self.subTest(url=bad), self.assertRaisesRegex(RuntimeError, 'GitHub'):
                updater._validate_url(bad)

    def test_apply_code_patch_verifies_hash_and_replaces_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app_dir = root / 'app'
            app_dir.mkdir()
            (app_dir / 'version.py').write_text("APP_VERSION = '2.0.1'\n", encoding='utf-8')

            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w') as zf:
                zf.writestr('version.py', "APP_VERSION = '2.0.2'\n")
            zip_bytes = buf.getvalue()

            info = updater.UpdateInfo(
                mode='patch',
                current_version='2.0.1',
                new_version='2.0.2',
                runtime_version='2',
                url='https://github.com/trantuanan2004tq-debug/videoAI/releases/download/v2.0.2/app_patch.zip',
                sha256=_sha256(zip_bytes),
                size=len(zip_bytes),
            )
            with patch('updater.DATA', root / 'data'), \
                    patch('updater.urllib.request.urlopen', return_value=_FakeResponse(zip_bytes)):
                updated = updater.apply_code_patch(info, app_dir=app_dir)
            self.assertEqual(updated, ['version.py'])
            self.assertEqual((app_dir / 'version.py').read_text(encoding='utf-8'), "APP_VERSION = '2.0.2'\n")
            self.assertEqual(
                (root / 'data' / 'updates' / 'backup_2.0.1' / 'version.py').read_text(encoding='utf-8'),
                "APP_VERSION = '2.0.1'\n",
            )

            bad_info = updater.UpdateInfo(**{**vars(info), 'sha256': '0' * 64})
            with patch('updater.DATA', root / 'data'), \
                    patch('updater.urllib.request.urlopen', return_value=_FakeResponse(zip_bytes)), \
                    self.assertRaisesRegex(RuntimeError, 'SHA256'):
                updater.apply_code_patch(bad_info, app_dir=app_dir)

    def test_apply_code_patch_rejects_zip_slip_and_invalid_python(self):
        cases = [
            ('../escape.py', 'x = 1\n', 'không hợp lệ'),
            ('version.py', 'def broken(:\n', 'lỗi cú pháp'),
        ]
        for filename, content, pattern in cases:
            with self.subTest(filename=filename), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                app_dir = root / 'app'
                app_dir.mkdir()
                (app_dir / 'version.py').write_text("APP_VERSION = '2.0.1'\n", encoding='utf-8')
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, 'w') as zf:
                    zf.writestr(filename, content)
                zip_bytes = buf.getvalue()
                info = updater.UpdateInfo(
                    mode='patch',
                    current_version='2.0.1',
                    new_version='2.0.2',
                    runtime_version='2',
                    url='https://github.com/trantuanan2004tq-debug/videoAI/releases/download/v2.0.2/app_patch.zip',
                    sha256=_sha256(zip_bytes),
                    size=len(zip_bytes),
                )
                with patch('updater.DATA', root / 'data'), \
                        patch('updater.urllib.request.urlopen', return_value=_FakeResponse(zip_bytes)), \
                        self.assertRaisesRegex(RuntimeError, pattern):
                    updater.apply_code_patch(info, app_dir=app_dir)
                self.assertEqual((app_dir / 'version.py').read_text(encoding='utf-8'), "APP_VERSION = '2.0.1'\n")

    def test_make_update_artifacts_builds_valid_manifest_and_zip(self):
        repo_root = Path(__file__).resolve().parent.parent
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / 'release'
            fake_exe = Path(tmp) / 'DoRaStudio_Setup_2.0_x64.exe'
            fake_exe.write_bytes(b'installer-fixture')
            subprocess.run(
                [
                    sys.executable,
                    str(repo_root / 'build' / 'make_update_artifacts.py'),
                    '--out-dir', str(out_dir),
                    '--tag', 'v2.0.1',
                    '--installer', str(fake_exe),
                    '--notes', 'Test release',
                ],
                check=True,
                capture_output=True,
            )
            manifest = json.loads((out_dir / 'update-manifest.json').read_text(encoding='utf-8'))
            patch_zip = out_dir / 'app_patch.zip'
            self.assertEqual(manifest['patch']['sha256'], _sha256(patch_zip.read_bytes()))
            self.assertEqual(manifest['installer']['sha256'], _sha256(b'installer-fixture'))
            with zipfile.ZipFile(patch_zip, 'r') as zf:
                self.assertEqual(set(zf.namelist()), set(updater.PATCH_FILES))
            with patch('updater.fetch_manifest', return_value=manifest):
                self.assertEqual(updater.check_for_update(current_version='2.0.4', current_runtime='1').mode,
                                 'installer')
                self.assertEqual(updater.check_for_update(current_version='2.0.4',
                                                          current_runtime=updater.RUNTIME_VERSION).mode, 'patch')

    def test_runtime_mismatch_cannot_reuse_earlier_installer(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = Path(tmp) / 'old.json'
            old.write_text(json.dumps({'runtime_version': '1', 'installer': {'url': 'old.exe'}}))
            script = Path(__file__).resolve().parents[1] / 'build' / 'make_update_artifacts.py'
            result = subprocess.run([sys.executable, str(script), '--tag', 'vtest', '--out-dir', tmp,
                                     '--previous-manifest', str(old)], capture_output=True, text=True)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn('Runtime changed', result.stderr)
            self.assertFalse((Path(tmp) / 'update-manifest.json').exists())

    def test_apply_code_patch_allows_safe_flat_python_module_for_future_patches(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            app_dir = root / 'app'
            app_dir.mkdir()
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, 'w') as zf:
                zf.writestr('helper_mod.py', 'VALUE = 42\n')
            zip_bytes = buf.getvalue()
            info = updater.UpdateInfo(
                mode='patch',
                current_version='2.0.5',
                new_version='2.0.6',
                runtime_version='2',
                url='https://github.com/trantuanan2004tq-debug/videoAI/releases/download/v2.0.6/app_patch.zip',
                sha256=_sha256(zip_bytes),
                size=len(zip_bytes),
            )
            with patch('updater.DATA', root / 'data'), \
                    patch('updater.urllib.request.urlopen', return_value=_FakeResponse(zip_bytes)):
                updated = updater.apply_code_patch(info, app_dir=app_dir)
            self.assertEqual(updated, ['helper_mod.py'])
            self.assertEqual((app_dir / 'helper_mod.py').read_text(encoding='utf-8'), 'VALUE = 42\n')

    def test_app_update_handlers_silent_on_auto_error_and_relaunch_on_patch(self):
        window = Mock(worker=None)
        with patch('app.messagebox.showerror') as show_err:
            app_mod.App._on_update_checked(window, False, None, 'offline')
        show_err.assert_not_called()

        info = updater.UpdateInfo(
            mode='patch',
            current_version='2.0.1',
            new_version='2.0.2',
            runtime_version='2',
            url='https://github.com/trantuanan2004tq-debug/videoAI/releases/download/v2.0.2/app_patch.zip',
            sha256='a' * 64,
            size=1024,
        )
        with patch('app.messagebox.showinfo'), patch('app.relaunch_app') as relaunch:
            app_mod.App._on_update_applied(window, 'patch', (info, ['app.py']), None)
        relaunch.assert_called_once()
        window.destroy.assert_called_once()


if __name__ == '__main__':
    unittest.main()
