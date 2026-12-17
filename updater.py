"""Two-tier updater for DoRa Studio: fast Python code patches and full EXE upgrades."""
from __future__ import annotations

import hashlib
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Callable
from urllib.parse import urlparse

from pipeline import Cancelled, DATA
from version import APP_VERSION, MANIFEST_URL, PATCH_FILES, RUNTIME_VERSION

APP_DIR = Path(__file__).resolve().parent
INSTALL_ROOT = APP_DIR.parent
ALLOWED_HOSTS = (
    'github.com',
    'objects.githubusercontent.com',
    'release-assets.githubusercontent.com',
    'codeload.github.com',
)
MAX_PATCH_BYTES = 10 * 1024 * 1024  # 10 MiB safety cap for Python code patch
USER_AGENT = f'DoRaStudio/{APP_VERSION}'


@dataclass(frozen=True)
class UpdateInfo:
    mode: str  # 'patch' or 'installer'
    current_version: str
    new_version: str
    runtime_version: str
    url: str
    sha256: str
    size: int
    notes: str = ''


def parse_version(text: str) -> tuple[int, ...]:
    cleaned = str(text or '').strip().lstrip('vV')
    parts = []
    for token in cleaned.split('.'):
        digits = ''.join(ch for ch in token if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts) or (0,)


def _version_gt(remote: str, local: str) -> bool:
    a, b = parse_version(remote), parse_version(local)
    width = max(len(a), len(b))
    a = a + (0,) * (width - len(a))
    b = b + (0,) * (width - len(b))
    return a > b


def local_runtime_version(install_root: Path | None = None) -> str:
    root = install_root or INSTALL_ROOT
    marker = root / 'runtime_version.txt'
    try:
        value = marker.read_text(encoding='utf-8').strip()
        if value:
            return value
    except OSError:
        pass
    return RUNTIME_VERSION


def _validate_url(url: str) -> str:
    parsed = urlparse(str(url or '').strip())
    host = (parsed.hostname or '').lower()
    if parsed.scheme != 'https' or not any(host == h or host.endswith('.' + h) for h in ALLOWED_HOSTS):
        raise RuntimeError(f'URL cập nhật không nằm trong tên miền GitHub hợp lệ: {url}')
    return parsed.geturl()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest().lower()


def _request(url: str) -> urllib.request.Request:
    return urllib.request.Request(_validate_url(url), headers={'User-Agent': USER_AGENT})


def fetch_manifest(manifest_url: str = MANIFEST_URL, timeout: float = 15.0) -> dict:
    try:
        with urllib.request.urlopen(_request(manifest_url), timeout=timeout) as resp:
            raw = resp.read(256 * 1024)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise RuntimeError('Chưa có bản phát hành cập nhật nào trên GitHub Releases.') from exc
        raise RuntimeError(f'Không kiểm tra được cập nhật (HTTP {exc.code}).') from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f'Không kết nối được máy chủ cập nhật: {exc}') from exc
    try:
        data = json.loads(raw.decode('utf-8'))
    except (UnicodeDecodeError, ValueError) as exc:
        raise RuntimeError('Tệp thông tin cập nhật không hợp lệ.') from exc
    if not isinstance(data, dict):
        raise RuntimeError('Tệp thông tin cập nhật không hợp lệ.')
    return data


def check_for_update(
    *,
    current_version: str = APP_VERSION,
    current_runtime: str | None = None,
    manifest_url: str = MANIFEST_URL,
    timeout: float = 15.0,
) -> UpdateInfo | None:
    manifest = fetch_manifest(manifest_url=manifest_url, timeout=timeout)
    remote_version = str(manifest.get('app_version') or '').strip()
    remote_runtime = str(manifest.get('runtime_version') or RUNTIME_VERSION).strip()
    local_rt = current_runtime if current_runtime is not None else local_runtime_version()
    if not remote_version:
        raise RuntimeError('Thiếu thông tin phiên bản trong tệp cập nhật.')

    runtime_changed = _version_gt(remote_runtime, local_rt)
    version_newer = _version_gt(remote_version, current_version)
    if not version_newer and not runtime_changed:
        return None

    notes = str(manifest.get('notes') or '').strip()
    patch_entry = manifest.get('patch') if isinstance(manifest.get('patch'), dict) else None
    installer_entry = manifest.get('installer') if isinstance(manifest.get('installer'), dict) else None

    if not runtime_changed and patch_entry and patch_entry.get('url') and patch_entry.get('sha256'):
        mode, entry = 'patch', patch_entry
    elif installer_entry and installer_entry.get('url') and installer_entry.get('sha256'):
        mode, entry = 'installer', installer_entry
    else:
        raise RuntimeError('Bản phát hành chưa có tệp cập nhật hợp lệ.')

    return UpdateInfo(
        mode=mode,
        current_version=current_version,
        new_version=remote_version,
        runtime_version=remote_runtime,
        url=_validate_url(str(entry['url'])),
        sha256=str(entry['sha256']).strip().lower(),
        size=int(entry.get('size') or 0),
        notes=notes,
    )


def download_file(
    url: str,
    dest: Path,
    expected_sha256: str,
    *,
    progress: Callable[[float], None] | None = None,
    stop: Event | None = None,
    max_bytes: int | None = None,
    timeout: float = 30.0,
) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + '.part')
    digest = hashlib.sha256()
    downloaded = 0
    try:
        with urllib.request.urlopen(_request(url), timeout=timeout) as resp, part.open('wb') as out:
            total = int(resp.headers.get('Content-Length') or 0)
            while True:
                if stop and stop.is_set():
                    raise Cancelled('Đã hủy tải bản cập nhật.')
                chunk = resp.read(65536)
                if not chunk:
                    break
                downloaded += len(chunk)
                if max_bytes and downloaded > max_bytes:
                    raise RuntimeError('Gói cập nhật vượt quá dung lượng cho phép.')
                out.write(chunk)
                digest.update(chunk)
                if progress and total > 0:
                    progress(min(100.0, downloaded * 100.0 / total))
        actual = digest.hexdigest().lower()
        if actual != expected_sha256.strip().lower():
            raise RuntimeError('Tệp tải về không khớp mã kiểm tra SHA256. Đã hủy cập nhật để đảm bảo an toàn.')
        part.replace(dest)
        if progress:
            progress(100.0)
        return dest
    except BaseException:
        try:
            part.unlink(missing_ok=True)
        except OSError:
            pass
        raise


def apply_code_patch(
    info: UpdateInfo,
    *,
    app_dir: Path | None = None,
    progress: Callable[[float], None] | None = None,
    stop: Event | None = None,
) -> list[str]:
    if info.mode != 'patch':
        raise ValueError('Bản cập nhật này yêu cầu chạy bộ cài đầy đủ.')
    target_dir = (app_dir or APP_DIR).resolve()
    updates_dir = DATA / 'updates'
    updates_dir.mkdir(parents=True, exist_ok=True)
    zip_path = updates_dir / f'app_patch_{info.new_version}.zip'
    download_file(info.url, zip_path, info.sha256, progress=progress, stop=stop, max_bytes=MAX_PATCH_BYTES)

    allowed = set(PATCH_FILES)
    updated: list[str] = []
    with tempfile.TemporaryDirectory(prefix='dora-patch-', dir=updates_dir) as tmp:
        stage = Path(tmp)
        with zipfile.ZipFile(zip_path, 'r') as zf:
            members = zf.infolist()
            if not members:
                raise RuntimeError('Gói vá cập nhật rỗng.')
            for member in members:
                if member.is_dir():
                    continue
                name = member.filename.replace('\\', '/')
                safe_module = bool(re.fullmatch(r'[A-Za-z][A-Za-z0-9_]*\.py', name))
                if '/' in name or (name not in allowed and not safe_module):
                    raise RuntimeError(f'Gói vá chứa tệp không hợp lệ: {member.filename}')
                out_file = stage / name
                with zf.open(member, 'r') as src, out_file.open('wb') as dst:
                    shutil.copyfileobj(src, dst)
                try:
                    py_compile.compile(str(out_file), doraise=True)
                except py_compile.PyCompileError as exc:
                    raise RuntimeError(f'Tệp cập nhật {name} bị lỗi cú pháp: {exc}') from exc
                updated.append(name)

        if not updated:
            raise RuntimeError('Gói vá không chứa tệp ứng dụng nào.')

        backup_dir = updates_dir / f'backup_{info.current_version}'
        backup_dir.mkdir(parents=True, exist_ok=True)
        replaced: list[tuple[Path, Path | None]] = []
        try:
            for name in updated:
                dest_file = target_dir / name
                backup_file = backup_dir / name
                had_original = dest_file.is_file()
                if had_original:
                    shutil.copy2(dest_file, backup_file)
                tmp_target = target_dir / f'.{name}.updating'
                shutil.copy2(stage / name, tmp_target)
                tmp_target.replace(dest_file)
                replaced.append((dest_file, backup_file if had_original else None))
        except OSError as exc:
            for dest_file, backup_file in reversed(replaced):
                try:
                    if backup_file and backup_file.is_file():
                        shutil.copy2(backup_file, dest_file)
                except OSError:
                    pass
            raise RuntimeError(f'Không ghi đè được tệp cập nhật trong {target_dir}: {exc}') from exc
    return updated


def download_installer(
    info: UpdateInfo,
    *,
    progress: Callable[[float], None] | None = None,
    stop: Event | None = None,
) -> Path:
    if info.mode != 'installer':
        raise ValueError('Bản cập nhật này không phải bộ cài đặt đầy đủ.')
    updates_dir = DATA / 'updates'
    filename = Path(urlparse(info.url).path).name or f'DoRaStudio_Setup_{info.new_version}_x64.exe'
    dest = updates_dir / filename
    return download_file(info.url, dest, info.sha256, progress=progress, stop=stop)


def _detached_flags() -> int:
    if sys.platform != 'win32':
        return 0
    return getattr(subprocess, 'DETACHED_PROCESS', 0) | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)


def launch_installer(installer_path: Path) -> None:
    args = [str(installer_path), '/CLOSEAPPLICATIONS', '/RESTARTAPPLICATIONS']
    subprocess.Popen(args, cwd=str(installer_path.parent), close_fds=True, creationflags=_detached_flags())


def relaunch_app(app_dir: Path | None = None) -> None:
    target_app = (app_dir or APP_DIR).resolve()
    launcher_exe = target_app.parent / 'DoRaStudio.exe'
    flags = _detached_flags()
    if sys.platform == 'win32' and launcher_exe.is_file():
        subprocess.Popen([str(launcher_exe)], cwd=str(launcher_exe.parent), close_fds=True, creationflags=flags)
        return
    subprocess.Popen([sys.executable, str(target_app / 'app.py')], cwd=str(target_app), close_fds=True, creationflags=flags)
