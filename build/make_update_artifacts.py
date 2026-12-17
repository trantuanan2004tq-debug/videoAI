"""Build app_patch.zip and update-manifest.json for GitHub Releases."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from version import APP_VERSION, GITHUB_REPO, PATCH_FILES, RUNTIME_VERSION  # noqa: E402


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(65536), b''):
            digest.update(chunk)
    return digest.hexdigest().lower()


def build_patch_zip(dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(dest, 'w', compression=zipfile.ZIP_DEFLATED) as zf:
        for name in PATCH_FILES:
            src = ROOT / name
            if not src.is_file():
                raise FileNotFoundError(f'Missing patch source file: {src}')
            zf.write(src, arcname=name)
    return dest


def main() -> None:
    parser = argparse.ArgumentParser(description='Generate app_patch.zip and update-manifest.json.')
    parser.add_argument('--out-dir', type=Path, default=ROOT / 'release')
    parser.add_argument('--tag', required=True, help='GitHub Release tag (e.g. v2.0)')
    parser.add_argument('--repo', default=GITHUB_REPO)
    parser.add_argument('--installer', type=Path, default=None, help='Path to local installer EXE')
    parser.add_argument('--previous-manifest', type=Path, default=None, help='Reuse installer info from an existing manifest')
    parser.add_argument('--notes', default='', help='Short release summary shown in update prompt')
    args = parser.parse_args()

    out_dir = args.out_dir.resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    patch_zip = build_patch_zip(out_dir / 'app_patch.zip')
    base_url = f'https://github.com/{args.repo}/releases/download/{args.tag}'

    installer_info = None
    if args.installer and args.installer.is_file():
        installer_info = {
            'url': f'{base_url}/{args.installer.name}',
            'sha256': sha256_file(args.installer),
            'size': args.installer.stat().st_size,
        }
    elif args.previous_manifest and args.previous_manifest.is_file():
        prev = json.loads(args.previous_manifest.read_text(encoding='utf-8'))
        if str(prev.get('runtime_version')) != RUNTIME_VERSION:
            raise SystemExit('Runtime changed. Build the full Windows installer before publishing patches.')
        if isinstance(prev.get('installer'), dict):
            installer_info = prev['installer']
    if not installer_info:
        raise SystemExit('A full installer is required for upgrades from earlier runtimes.')

    manifest = {
        'app_version': APP_VERSION,
        'runtime_version': RUNTIME_VERSION,
        'notes': args.notes.strip(),
        'patch': {
            'url': f'{base_url}/{patch_zip.name}',
            'sha256': sha256_file(patch_zip),
            'size': patch_zip.stat().st_size,
        },
        'installer': installer_info,
    }
    manifest_path = out_dir / 'update-manifest.json'
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(f'Wrote {patch_zip} ({patch_zip.stat().st_size} bytes) and {manifest_path}')


if __name__ == '__main__':
    main()
