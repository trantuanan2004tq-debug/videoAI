"""Application and bundled runtime versions for DoRa Studio."""
from __future__ import annotations

APP_VERSION = '2.0.4'
# Runtime 2 updaters cannot install the new voices.py module via patch.
RUNTIME_VERSION = '3'
GITHUB_REPO = 'trantuanan2004tq-debug/videoAI'
MANIFEST_URL = f'https://github.com/{GITHUB_REPO}/releases/latest/download/update-manifest.json'
PATCH_FILES = ('app.py', 'pipeline.py', 'supervisor.py', 'voices.py', 'updater.py', 'version.py')
