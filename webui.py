"""Native WebView2 (pywebview) VIP PRO Studio shell and local loopback API server for DoRa Studio."""
from __future__ import annotations

import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from collections import deque
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from app import (
    NAV_META,
    PIPELINE_STEPS,
    SMART_PRESETS,
    _step_index_from_status,
    connect_history,
    open_path,
    record,
    run_batch,
    run_voice_preview,
)
from pipeline import (
    AUDIO_IMPORT_EXTS,
    CUSTOM_VOICE_PREFIX,
    Cancelled,
    Config,
    DATA,
    DEFAULT_VIENEU_MODE,
    DEFAULT_VOICE_PITCH,
    MUSIC_MODES,
    MUSIC_MODE_LABELS,
    PROVIDER_DEFAULTS,
    Pipeline,
    Segment,
    TRANSLATION_STYLES,
    TRANSLATOR_LABELS,
    TRANSLATOR_PROVIDERS,
    TTS_PROVIDERS,
    TTS_PROVIDER_DEFAULTS,
    TTS_PROVIDER_LABELS,
    TTS_VOICES_BY_PROVIDER,
    VIENEU_MODES,
    VOICES,
    VOICE_PITCHES,
    VOICE_SPEEDS,
    WindowsMicRecorder,
    delete_custom_voice,
    delete_series_memory,
    enroll_custom_voice,
    extract_source,
    get_vieneu_voice_choices,
    list_custom_voices,
    list_series_names,
    load_settings,
    normalize_vieneu_mode,
    normalize_voice_pitch,
    normalize_voice_speed,
    save_settings,
    select_voice,
    test_translator_connection,
    tool,
)
from supervisor import VideoJob
from t2v import (
    SAMPLE_PROMPT_TEMPLATE,
    SceneCard,
    StoryboardProject,
    T2V_ASPECT_RATIOS,
    T2V_DURATIONS,
    T2V_GUIDE_TEXT,
    T2V_PROVIDERS,
    T2V_PROVIDER_DEFAULTS,
    T2V_PROVIDER_LABELS,
    T2V_RESOLUTIONS,
    T2V_SCENE_COUNTS,
    T2V_VISUAL_STYLES,
    audit_director_prompt,
    build_storyboard_from_source,
    enhance_scenes_with_director_ai,
    export_clean_prompts_txt,
    export_prompt_txt,
    extract_script_from_source,
    format_scene_prompt_for_web,
    generate_scene_video,
    generate_storyboard_from_script,
    load_t2v_project,
    load_t2v_settings,
    match_clips_to_scenes,
    merge_storyboard_video,
    parse_prompt_txt,
    save_t2v_project,
    save_t2v_settings,
)
from updater import (
    UpdateInfo,
    apply_code_patch,
    check_for_update,
    download_installer,
    launch_installer,
    local_runtime_version,
    relaunch_app,
)
from version import APP_VERSION, RUNTIME_VERSION


def _detect_gpu_label() -> str:
    """Quick best-effort GPU encoder label without blocking startup."""
    try:
        ff = tool('ffmpeg')
        out = subprocess.check_output(
            [ff, '-hide_banner', '-encoders'],
            stderr=subprocess.STDOUT,
            text=True,
            timeout=3,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0) if sys.platform == 'win32' else 0,
        )
        for enc, label in (
            ('h264_nvenc', 'NVIDIA NVENC'),
            ('h264_qsv', 'Intel QuickSync'),
            ('h264_amf', 'AMD AMF'),
        ):
            if enc in out:
                return label
    except Exception:
        pass
    return 'CPU x264'


def _dir_size_bytes(path: Path, *, max_entries: int = 2500) -> int:
    total = 0
    count = 0
    if not path.exists():
        return 0
    try:
        for root, _, files in os.walk(path):
            for name in files:
                count += 1
                if count > max_entries:
                    return total
                try:
                    total += (Path(root) / name).stat().st_size
                except OSError:
                    pass
    except OSError:
        pass
    return total


def _apply_windows_dark_titlebar_for_pid(title_prefix: str = 'DoRa Studio') -> None:
    """Apply Windows 10/11 dark titlebar attribute (DWMWA_USE_IMMERSIVE_DARK_MODE) to our WebView2 window."""
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        from ctypes import wintypes

        pid = os.getpid()
        user32 = ctypes.windll.user32
        dwmapi = ctypes.windll.dwmapi
        matched: list[int] = []

        WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

        def _cb(hwnd, _lparam):
            if not user32.IsWindowVisible(hwnd):
                return True
            win_pid = wintypes.DWORD()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(win_pid))
            if win_pid.value != pid:
                return True
            buf = ctypes.create_unicode_buffer(256)
            user32.GetWindowTextW(hwnd, buf, 256)
            if buf.value.startswith(title_prefix):
                matched.append(hwnd)
            return True

        user32.EnumWindows(WNDENUMPROC(_cb), 0)
        val = ctypes.c_int(1)
        for hwnd in matched:
            for attr in (20, 19):
                dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(val), ctypes.sizeof(val))
    except Exception:
        pass


def _clipboard_get() -> str:
    try:
        from tkinter import Tk
        r = Tk()
        r.withdraw()
        try:
            text = r.clipboard_get()
        finally:
            r.destroy()
        return str(text or '')
    except Exception:
        return ''


def _clipboard_set(text: str) -> bool:
    try:
        from tkinter import Tk
        r = Tk()
        r.withdraw()
        try:
            r.clipboard_clear()
            r.clipboard_append(text)
            r.update()
        finally:
            r.destroy()
        return True
    except Exception:
        return False


def _format_size(num_bytes: int) -> str:
    if num_bytes >= 1024 ** 3:
        return f'{num_bytes / (1024 ** 3):.2f} GB'
    if num_bytes >= 1024 ** 2:
        return f'{num_bytes / (1024 ** 2):.1f} MB'
    if num_bytes >= 1024:
        return f'{num_bytes / 1024:.0f} KB'
    return f'{num_bytes} B'


def _classify_source(src: str) -> tuple[str, str]:
    s = src.strip()
    low = s.lower()
    if 'youtube.com' in low or 'youtu.be' in low:
        return 'YouTube', s
    if 'douyin.com' in low:
        return 'Douyin', s
    if 'tiktok.com' in low:
        return 'TikTok', s
    if 'bilibili.com' in low or 'b23.tv' in low:
        return 'Bilibili', s
    if 'facebook.com' in low or 'fb.watch' in low:
        return 'Facebook', s
    if low.startswith('http://') or low.startswith('https://'):
        return 'Link Web', s
    p = Path(s)
    return 'File máy', p.name or s


class DoRaBackend:
    """Thread-safe controller backing the VIP PRO WebView2 interface."""

    def __init__(self, *, check_updates_on_start: bool = True):
        self.token = secrets.token_urlsafe(24)
        self._lock = threading.RLock()
        self._window: Any = None
        self._shutdown_cb = None
        self._rev = 1
        self._runtime_version = local_runtime_version()
        self._cached_vieneu_voices: list[dict[str, Any]] | None = None
        self._cached_series_names: list[str] | None = None
        self._cached_state_rev = 0
        self._cached_state_bytes: bytes | None = None

        self.settings: dict[str, Any] = load_settings()
        self.t2v_settings: dict[str, Any] = load_t2v_settings()

        # Dubbing state
        self.queue: list[dict[str, str]] = []
        self.dub_busy = False
        self.dub_progress = 0.0
        self.dub_step = -1
        self.dub_failed = False
        self.dub_status = 'Sẵn sàng — Dán link hoặc chọn video để bắt đầu'
        self.dub_logs: deque[dict[str, str]] = deque(maxlen=600)
        self.dub_stop = threading.Event()
        self.dub_worker: threading.Thread | None = None
        self.last_output_dir: Path | None = None

        # Pending bilingual subtitle review state
        self._review_evt: threading.Event | None = None
        self._review_result: dict[str, Any] | None = None
        self._review_payload: dict[str, Any] | None = None

        # Voice preview audio & mic recorder state
        self.preview_busy = False
        self.preview_audio_id: str | None = None
        self._preview_temp_dir = Path(tempfile.mkdtemp(prefix='dora-webui-preview-'))
        self._mic_recorder: WindowsMicRecorder | None = None
        self._mic_recording = False
        self._mic_started_at = 0.0
        self._mic_wav_path: Path | None = None

        # Text-to-Video storyboard state
        self.t2v_source_url = ''
        self.t2v_source_title = ''
        self.t2v_characters = ''
        self.t2v_scenes: list[SceneCard] = []
        self.t2v_busy = False
        self.t2v_failed = False
        self.t2v_progress = 0.0
        self.t2v_status = 'Sẵn sàng — Dán link YouTube → Copy sang muse.ai → Nạp clip & Ghép MP4'
        self.t2v_logs: deque[str] = deque(maxlen=300)
        self.t2v_stop = threading.Event()
        self.t2v_worker: threading.Thread | None = None
        self.t2v_last_merged: Path | None = None
        self.t2v_last_dir: Path | None = None

        # Updater state
        self.update_info: UpdateInfo | None = None
        self.update_busy = False
        self.update_progress = 0.0
        self.update_status = ''
        self.update_error = ''
        self.update_check_done = False

        # Media registry: safe id -> absolute Path (only explicitly registered files may be streamed)
        self._media_map: dict[str, Path] = {}
        self._media_reverse: dict[str, str] = {}

        # Hardware telemetry (probed in background so startup is instant)
        self.gpu_label = 'Đang kiểm tra…'
        self.models_size = '…'
        threading.Thread(target=self._probe_telemetry, daemon=True).start()

        self._append_dub_log(
            f'DoRa Studio v{APP_VERSION} VIP PRO sẵn sàng · Bộ dịch: '
            f'{TRANSLATOR_LABELS.get(self.settings["translator"], self.settings["translator"])} · '
            f'Giọng: {TTS_PROVIDER_LABELS.get(self.settings["tts_provider"], self.settings["tts_provider"])}.',
            'ok',
        )

        if check_updates_on_start:
            threading.Thread(target=self._delayed_auto_update_check, daemon=True).start()

    def _bump(self, *, voices: bool = False, series: bool = False) -> None:
        with self._lock:
            self._rev += 1
            self._cached_state_bytes = None
            if voices:
                self._cached_vieneu_voices = None
            if series:
                self._cached_series_names = None

    # -------------------- TELEMETRY & MEDIA REGISTRY --------------------
    def _probe_telemetry(self) -> None:
        gpu = _detect_gpu_label()
        models_dir = DATA / 'models'
        size_txt = _format_size(_dir_size_bytes(models_dir)) if models_dir.exists() else '0 MB'
        with self._lock:
            self.gpu_label = gpu
            self.models_size = size_txt
            self._bump()

    def register_media(self, path: str | Path) -> str:
        resolved = Path(path).expanduser().resolve()
        key = str(resolved)
        with self._lock:
            existing = self._media_reverse.get(key)
            if existing:
                return existing
            mid = secrets.token_urlsafe(10)
            self._media_map[mid] = resolved
            self._media_reverse[key] = mid
            return mid

    def resolve_media(self, media_id: str) -> Path | None:
        with self._lock:
            p = self._media_map.get(media_id)
        if p and p.is_file():
            return p
        return None

    def media_url(self, path: str | Path | None) -> str:
        if not path:
            return ''
        p = Path(path)
        if not p.is_file():
            return ''
        mid = self.register_media(p)
        return f'/media/{mid}?token={urllib.parse.quote(self.token)}'

    # -------------------- CATALOG & FULL STATE --------------------
    def get_catalog(self) -> dict[str, Any]:
        return {
            'app_version': APP_VERSION,
            'runtime_version': local_runtime_version(),
            'data_dir': str(DATA),
            'pipeline_steps': list(PIPELINE_STEPS),
            'presets': [
                {'key': k, 'title': t, 'badge': b, 'desc': d}
                for k, t, b, d in SMART_PRESETS
            ],
            'translator_providers': [
                {'key': k, 'label': TRANSLATOR_LABELS[k], 'defaults': PROVIDER_DEFAULTS[k]}
                for k in TRANSLATOR_PROVIDERS
            ],
            'translation_styles': [
                {'key': k, 'label': v[0]}
                for k, v in TRANSLATION_STYLES.items()
            ],
            'tts_providers': [
                {'key': k, 'label': TTS_PROVIDER_LABELS[k]}
                for k in TTS_PROVIDERS
            ],
            'piper_voices': [
                {'key': v.key, 'label': v.label, 'speakers': v.speakers, 'note': v.note}
                for v in VOICES
            ],
            'online_voices': {
                prov: [{'key': code, 'label': lbl} for code, lbl in voices]
                for prov, voices in TTS_VOICES_BY_PROVIDER.items()
            },
            'vieneu_modes': [{'key': code, 'label': lbl} for code, lbl in VIENEU_MODES],
            'voice_speeds': list(VOICE_SPEEDS),
            'voice_pitches': list(VOICE_PITCHES),
            'music_modes': [{'key': k, 'label': MUSIC_MODE_LABELS[k]} for k in MUSIC_MODES],
            't2v_providers': [
                {'key': k, 'label': T2V_PROVIDER_LABELS[k], 'defaults': T2V_PROVIDER_DEFAULTS[k]}
                for k in T2V_PROVIDERS
            ],
            't2v_scene_counts': list(T2V_SCENE_COUNTS),
            't2v_visual_styles': [
                {'key': k, 'label': v[0]} for k, v in T2V_VISUAL_STYLES.items()
            ],
            't2v_aspect_ratios': list(T2V_ASPECT_RATIOS),
            't2v_durations': list(T2V_DURATIONS),
            't2v_resolutions': list(T2V_RESOLUTIONS),
            't2v_guide': T2V_GUIDE_TEXT,
        }

    def _serialize_vieneu_voices(self) -> list[dict[str, Any]]:
        if self._cached_vieneu_voices is not None:
            return self._cached_vieneu_voices
        customs = {c['id']: c for c in list_custom_voices()}
        out = []
        for code, label in get_vieneu_voice_choices():
            is_custom = code.startswith(CUSTOM_VOICE_PREFIX)
            cid = code[len(CUSTOM_VOICE_PREFIX):] if is_custom else ''
            cinfo = customs.get(cid)
            ref_url = self.media_url(cinfo['audio']) if cinfo and cinfo.get('audio') else ''
            out.append({
                'key': code,
                'label': label,
                'custom': is_custom,
                'duration': round(float(cinfo.get('duration', 0.0)), 1) if cinfo else 0.0,
                'ref_url': ref_url,
            })
        self._cached_vieneu_voices = out
        return out

    def _get_series_names(self) -> list[str]:
        if self._cached_series_names is None:
            self._cached_series_names = list_series_names()
        return self._cached_series_names

    def _serialize_scenes(self) -> list[dict[str, Any]]:
        rows = []
        inc_voice = bool(self.t2v_settings.get('native_voice_prompt', True))
        for idx, card in enumerate(self.t2v_scenes):
            vpath = card.video_path or ''
            has_vid = bool(vpath and Path(vpath).is_file())
            dur = max(3, min(30, int(getattr(card, 'duration', 8) or 8)))
            audit = audit_director_prompt(
                card.prompt,
                narration=card.narration,
                duration=dur,
                include_voice=inc_voice,
            )
            rows.append({
                'index': idx,
                'title': card.title,
                'prompt': card.prompt,
                'narration': card.narration,
                'voice_direction': getattr(card, 'voice_direction', ''),
                'duration': dur,
                'status': card.status,
                'error': card.error,
                'video_path': vpath,
                'has_video': has_vid,
                'video_url': self.media_url(vpath) if has_vid else '',
                'audit': audit,
            })
        return rows

    def get_state(self) -> dict[str, Any]:
        with self._lock:
            upd = None
            if self.update_info is not None:
                upd = {
                    'mode': self.update_info.mode,
                    'current_version': self.update_info.current_version,
                    'new_version': self.update_info.new_version,
                    'size': self.update_info.size,
                    'notes': self.update_info.notes,
                }
            last_vid = self._resolve_last_dub_video()
            t2v_vid = self._resolve_last_t2v_video()
            return {
                'rev': self._rev,
                'settings': self.settings,
                't2v_settings': self.t2v_settings,
                'vieneu_voices': self._serialize_vieneu_voices(),
                'series_names': self._get_series_names(),
                'queue': list(self.queue),
                'dub': {
                    'busy': self.dub_busy,
                    'preview_busy': self.preview_busy,
                    'progress': round(self.dub_progress, 1),
                    'step': self.dub_step,
                    'failed': self.dub_failed,
                    'status': self.dub_status,
                    'logs': list(self.dub_logs)[-200:],
                    'last_video_url': self.media_url(last_vid) if last_vid else '',
                    'last_video_path': str(last_vid) if last_vid else '',
                    'review': self._review_payload,
                },
                't2v': {
                    'busy': self.t2v_busy,
                    'failed': self.t2v_failed,
                    'progress': round(self.t2v_progress, 1),
                    'status': self.t2v_status,
                    'source_url': self.t2v_source_url,
                    'source_title': self.t2v_source_title,
                    'characters': self.t2v_characters,
                    'scenes': self._serialize_scenes(),
                    'logs': list(self.t2v_logs)[-150:],
                    'last_video_url': self.media_url(t2v_vid) if t2v_vid else '',
                    'last_video_path': str(t2v_vid) if t2v_vid else '',
                },
                'mic': {
                    'recording': self._mic_recording,
                    'elapsed': round(max(0.0, time.monotonic() - self._mic_started_at), 1) if self._mic_recording else 0.0,
                },
                'update': {
                    'available': upd,
                    'busy': self.update_busy,
                    'progress': round(self.update_progress, 1),
                    'status': self.update_status,
                    'error': self.update_error,
                },
                'telemetry': {
                    'gpu': self.gpu_label,
                    'models_size': self.models_size,
                    'runtime_version': self._runtime_version,
                    'app_version': APP_VERSION,
                },
            }

    def get_state_bytes(self, client_rev: int | None = None) -> bytes:
        """Return pre-encoded UTF-8 JSON bytes for /api/state; short-circuit with zero I/O when rev matches."""
        with self._lock:
            if client_rev is not None and client_rev == self._rev and not self._mic_recording:
                return f'{{"unchanged":true,"rev":{self._rev}}}'.encode('ascii')
            if not self._mic_recording and self._cached_state_bytes is not None and self._cached_state_rev == self._rev:
                return self._cached_state_bytes
            raw = json.dumps(self.get_state(), ensure_ascii=False).encode('utf-8')
            if not self._mic_recording:
                self._cached_state_bytes = raw
                self._cached_state_rev = self._rev
            return raw

    # -------------------- SETTINGS & PRESETS --------------------
    def update_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for key in (
                'output', 'whisper', 'music_mode', 'burn', 'export_clean',
                'keep_resolution', 'hw_encode', 'cookies', 'music', 'mask',
                'voice', 'speaker_id', 'voice_speed', 'tts_provider', 'tts_pitch',
                'vieneu_mode', 'translator', 'translator_style', 'translator_context',
                'translator_series', 'translator_vision', 'translator_proofread',
                'review_subtitles',
            ):
                if key in patch:
                    self.settings[key] = patch[key]
            if 'music_mode' in patch:
                self.settings['keep'] = patch['music_mode'] != 'off'
            if isinstance(patch.get('providers'), dict):
                for pk, pval in patch['providers'].items():
                    if pk in self.settings['providers'] and isinstance(pval, dict):
                        self.settings['providers'][pk].update({
                            k: str(v) for k, v in pval.items() if k in ('model', 'base_url', 'api_key')
                        })
            if isinstance(patch.get('tts_providers'), dict):
                for tk, tval in patch['tts_providers'].items():
                    if tk in self.settings['tts_providers'] and isinstance(tval, dict):
                        self.settings['tts_providers'][tk].update({
                            k: str(v) for k, v in tval.items() if k in ('voice', 'api_key')
                        })
            save_settings(self.settings)
            self.settings = load_settings()
            self._bump()
            return self.settings

    def update_t2v_settings(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            for key in (
                'provider', 'scene_count', 'visual_style', 'aspect_ratio',
                'duration', 'resolution', 'prefix', 'output', 'auto_merge',
                'add_narration', 'burn_subtitles', 'native_voice_prompt', 'orig_audio_vol',
            ):
                if key in patch:
                    self.t2v_settings[key] = patch[key]
            if isinstance(patch.get('providers'), dict):
                for pk, pval in patch['providers'].items():
                    if pk in self.t2v_settings['providers'] and isinstance(pval, dict):
                        self.t2v_settings['providers'][pk].update({
                            k: str(v) for k, v in pval.items() if k in ('model', 'api_key')
                        })
            save_t2v_settings(self.t2v_settings)
            self.t2v_settings = load_t2v_settings()
            self._bump()
            return self.t2v_settings

    def apply_preset(self, preset_key: str) -> dict[str, Any]:
        if preset_key == 'fast':
            patch = {
                'whisper': 'base', 'music_mode': 'fast', 'keep_resolution': True,
                'export_clean': False, 'review_subtitles': False,
            }
        elif preset_key == 'balanced':
            patch = {
                'whisper': 'small', 'music_mode': 'demucs', 'translator_vision': True,
                'translator_proofread': True, 'keep_resolution': True, 'review_subtitles': False,
            }
        elif preset_key == 'max':
            patch = {
                'whisper': 'medium', 'music_mode': 'demucs', 'translator_vision': True,
                'translator_proofread': True, 'review_subtitles': True,
            }
        else:
            raise ValueError('Chế độ cấu hình không hợp lệ.')
        return self.update_settings(patch)

    # -------------------- MEDIA QUEUE --------------------
    def add_sources(self, raw_text: str) -> list[dict[str, str]]:
        added: list[dict[str, str]] = []
        with self._lock:
            existing = {item['source'] for item in self.queue}
            for line in str(raw_text or '').splitlines():
                src = extract_source(line)
                if not src or src in existing:
                    continue
                kind, title = _classify_source(src)
                entry = {
                    'id': secrets.token_hex(6),
                    'source': src,
                    'kind': kind,
                    'title': title,
                    'status': 'Sẵn sàng',
                }
                self.queue.append(entry)
                existing.add(src)
                added.append(entry)
            if added:
                self._bump()
        return added

    def remove_source(self, item_id: str) -> None:
        with self._lock:
            self.queue = [q for q in self.queue if q['id'] != item_id]
            self._bump()

    def clear_sources(self) -> None:
        with self._lock:
            self.queue.clear()
            self._bump()

    # -------------------- VOICE OPTIONS & CLONING --------------------
    def _build_voice_options(self) -> dict[str, Any]:
        s = self.settings
        prov = s.get('tts_provider', 'piper')
        speed = normalize_voice_speed(s.get('voice_speed', 1.0))
        if prov == 'piper':
            spec = select_voice(s.get('voice', VOICES[0].key), int(s.get('speaker_id', 0)))
            return {'voice': spec.key, 'speaker_id': int(s.get('speaker_id', 0)), 'voice_speed': speed}
        if prov == 'vieneu':
            cfg = s.get('tts_providers', {}).get('vieneu', TTS_PROVIDER_DEFAULTS['vieneu'])
            choices = get_vieneu_voice_choices()
            valid = {c for c, _ in choices}
            vcode = cfg.get('voice') if cfg.get('voice') in valid else choices[0][0]
            return {
                'voice': s.get('voice', VOICES[0].key),
                'speaker_id': int(s.get('speaker_id', 0)),
                'voice_speed': speed,
                'tts_provider': 'vieneu',
                'tts_voice': vcode,
                'tts_pitch': DEFAULT_VOICE_PITCH,
                'tts_api_key': '',
                'vieneu_mode': normalize_vieneu_mode(s.get('vieneu_mode', DEFAULT_VIENEU_MODE)),
            }
        cfg = s.get('tts_providers', {}).get(prov, TTS_PROVIDER_DEFAULTS[prov])
        voices = TTS_VOICES_BY_PROVIDER[prov]
        valid = {c for c, _ in voices}
        vcode = cfg.get('voice') if cfg.get('voice') in valid else voices[0][0]
        api_key = str(cfg.get('api_key', '')).strip() if prov in ('fpt', 'viettel') else ''
        if prov == 'fpt' and not api_key:
            raise ValueError('Chưa nhập API Key FPT.AI. Lấy key miễn phí tại console.fpt.ai.')
        if prov == 'viettel' and not api_key:
            raise ValueError('Chưa nhập Token Viettel AI. Lấy token tại viettelai.vn/dashboard/token.')
        return {
            'voice': s.get('voice', VOICES[0].key),
            'speaker_id': int(s.get('speaker_id', 0)),
            'voice_speed': speed,
            'tts_provider': prov,
            'tts_voice': vcode,
            'tts_pitch': normalize_voice_pitch(s.get('tts_pitch', DEFAULT_VOICE_PITCH)) if prov == 'edge' else DEFAULT_VOICE_PITCH,
            'tts_api_key': api_key,
        }

    def enroll_voice_from_path(self, source_path: str, name: str) -> dict[str, Any]:
        if self.dub_busy or self.preview_busy:
            raise RuntimeError('Đang có tiến trình xử lý, hãy đợi hoàn tất hoặc bấm Dừng.')
        profile = enroll_custom_voice(name or 'Giọng của tôi', Path(source_path))
        voice_id = f'{CUSTOM_VOICE_PREFIX}{profile["id"]}'
        self._bump(voices=True)
        self.update_settings({
            'tts_provider': 'vieneu',
            'tts_providers': {'vieneu': {'voice': voice_id, 'api_key': ''}},
        })
        self._append_dub_log(
            f'✓ Đã nạp giọng mẫu "{profile["name"]}" ({profile["duration"]:.1f}s) — bấm ▶ Nghe thử để kiểm tra!',
            'ok',
        )
        return profile

    def remove_custom_voice(self, voice_code: str) -> bool:
        if self.dub_busy or self.preview_busy:
            raise RuntimeError('Đang có tiến trình xử lý.')
        ok = delete_custom_voice(voice_code)
        if ok:
            self._bump(voices=True)
            choices = get_vieneu_voice_choices()
            if self.settings.get('tts_providers', {}).get('vieneu', {}).get('voice') == voice_code:
                self.update_settings({'tts_providers': {'vieneu': {'voice': choices[0][0], 'api_key': ''}}})
        return ok

    def mic_start(self) -> dict[str, Any]:
        with self._lock:
            if self._mic_recording:
                return {'recording': True}
            rec = WindowsMicRecorder()
            rec.start()
            self._mic_recorder = rec
            self._mic_recording = True
            self._mic_started_at = time.monotonic()
            self._mic_wav_path = self._preview_temp_dir / f'mic_{int(time.time())}.wav'
            self._bump()
        return {'recording': True}

    def mic_stop_and_enroll(self, name: str) -> dict[str, Any]:
        with self._lock:
            rec = self._mic_recorder
            wav = self._mic_wav_path
            self._mic_recording = False
            self._mic_recorder = None
            self._bump()
        if not rec or not wav:
            raise RuntimeError('Chưa bắt đầu thu âm.')
        try:
            saved = rec.stop_and_save(wav)
            return self.enroll_voice_from_path(str(saved), name or 'Giọng của tôi')
        finally:
            try:
                wav.unlink(missing_ok=True)
            except OSError:
                pass

    def mic_abort(self) -> None:
        with self._lock:
            rec = self._mic_recorder
            self._mic_recording = False
            self._mic_recorder = None
            self._bump()
        if rec:
            rec.abort()

    # -------------------- DUBBING & VOICE PREVIEW --------------------
    def _append_dub_log(self, text: str, level: str | None = None) -> None:
        with self._lock:
            for line in str(text).splitlines():
                tag = level
                if tag is None:
                    low = line.lower()
                    if line.startswith('--- Video'):
                        tag = 'video'
                    elif ('lỗi' in low and '0 lỗi' not in low) or 'thất bại' in low:
                        tag = 'err'
                    elif 'cảnh báo' in low:
                        tag = 'warn'
                    elif any(k in low for k in ('hoàn tất', 'thành công', 'sẵn sàng', 'đã áp dụng', '✓')):
                        tag = 'ok'
                    else:
                        tag = 'info'
                self.dub_logs.append({'text': line, 'level': tag})
            self._bump()

    def _emit_dub(self, event: tuple[str, Any]) -> None:
        key, value = event
        with self._lock:
            if key == 'log':
                self._append_dub_log(str(value))
                return
            elif key == 'progress':
                self.dub_progress = max(0.0, min(100.0, float(value)))
            elif key == 'path':
                self.last_output_dir = Path(value)
            elif key == 'status':
                st = str(value)
                self.dub_status = st
                idx = _step_index_from_status(st)
                if idx >= 0:
                    self.dub_step = idx
            elif key == 'preview_status':
                self.dub_status = str(value)
            elif key == 'done':
                done_txt = str(value)
                self.dub_busy = False
                self.preview_busy = False
                self.dub_status = done_txt
                self._append_dub_log(done_txt)
                if '0 lỗi' in done_txt and not done_txt.startswith('Đã dừng'):
                    self.dub_step = len(PIPELINE_STEPS)
                    self.dub_failed = False
                elif 'lỗi' in done_txt and '0 lỗi' not in done_txt:
                    self.dub_failed = True
                self._review_payload = None
                self._bump(series=True)
                threading.Thread(target=self._probe_telemetry, daemon=True).start()
                return
            self._bump()

    def _build_video_options(self) -> tuple[list[str], dict[str, Any]]:
        s = self.settings
        sources = [q['source'] for q in self.queue if q.get('source')]
        output = str(s.get('output', '')).strip().strip('"').strip()
        if not sources or not output:
            raise ValueError('Hãy thêm ít nhất một nguồn video và chọn thư mục lưu kết quả.')
        music = float(s.get('music', 35.0))
        mask = int(s.get('mask', 0))
        if not 0 <= music <= 100 or not 0 <= mask <= 40:
            raise ValueError('Âm lượng nhạc nền 0–100%, vùng che 0–40%.')
        cookies_text = str(s.get('cookies', '')).strip().strip('"').strip()
        cookies_path = Path(cookies_text).expanduser() if cookies_text else None
        if cookies_path and not cookies_path.is_file():
            raise ValueError(f'File cookies không tồn tại: {cookies_path}')
        translator = str(s.get('translator', 'gemini')).strip().lower()
        if translator not in TRANSLATOR_PROVIDERS:
            translator = 'marian'
        pcfg = s.get('providers', {}).get(translator, PROVIDER_DEFAULTS[translator])
        api_key = str(pcfg.get('api_key', '')).strip()
        if translator in ('gemini', 'openai') and not api_key:
            raise ValueError(
                f'Chưa nhập API Key cho {TRANSLATOR_LABELS.get(translator, translator)}. '
                'Vào mục "AI & Xuất Video → Bộ dịch AI" để dán API key miễn phí (hoặc chọn Ollama / MarianMT).'
            )
        tool('ffmpeg')
        tool('ffprobe')
        music_mode = str(s.get('music_mode', 'demucs'))
        if music_mode not in MUSIC_MODES:
            music_mode = 'demucs'
        return sources, {
            'output': Path(output).expanduser(),
            'whisper': str(s.get('whisper', 'small')),
            'keep_music': music_mode != 'off',
            'music_mode': music_mode,
            'music_volume': music / 100.0,
            'mask_percent': mask,
            'cookies_file': cookies_path,
            'burn': bool(s.get('burn', True)),
            'keep_resolution': bool(s.get('keep_resolution', True)),
            'hw_encode': bool(s.get('hw_encode', True)),
            'translator': translator,
            'translator_model': str(pcfg.get('model', '')).strip(),
            'translator_base_url': str(pcfg.get('base_url', '')).strip(),
            'translator_style': str(s.get('translator_style', 'movie')),
            'translator_api_key': api_key,
            'translator_context': str(s.get('translator_context', '')).strip(),
            'translator_series': str(s.get('translator_series', '')).strip(),
            'translator_vision': bool(s.get('translator_vision', True)),
            'translator_proofread': bool(s.get('translator_proofread', True)),
            'review_subtitles': bool(s.get('review_subtitles', False)),
            'export_clean': bool(s.get('export_clean', False)),
            **self._build_voice_options(),
        }

    def _request_subtitle_review(self, dest: Path, index: int, total: int) -> bool:
        rows = Pipeline._read_rows(dest / 'transcript.json')
        bible_summary = ''
        pronoun_rules: list[str] = []
        bible_path = dest / '_work' / 'script_bible.json'
        if bible_path.is_file():
            try:
                b = json.loads(bible_path.read_text(encoding='utf-8'))
                bible_summary = str(b.get('summary') or '').strip()
                pronoun_rules = [str(x) for x in (b.get('pronoun_rules') or [])][:8]
            except Exception:
                pass
        evt = threading.Event()
        result: dict[str, Any] = {'approved': False}
        with self._lock:
            self._review_evt = evt
            self._review_result = result
            self._review_payload = {
                'dest': str(dest),
                'index': index,
                'total': total,
                'summary': bible_summary,
                'pronoun_rules': pronoun_rules,
                'rows': [
                    {'i': i, 'start': round(r.start, 2), 'end': round(r.end, 2), 'zh': r.zh, 'vi': r.vi}
                    for i, r in enumerate(rows)
                ],
            }
            self.dub_status = f'Tạm dừng · Đang chờ bạn xem & sửa phụ đề (Video {index}/{total})'
            self._bump()
        while not evt.wait(0.2):
            if self.dub_stop.is_set():
                with self._lock:
                    self._review_payload = None
                    self._bump()
                return False
        with self._lock:
            self._review_payload = None
            self._bump()
        return bool(result.get('approved'))

    def submit_subtitle_review(self, approved: bool, edited_vi: list[str] | None = None) -> dict[str, Any]:
        with self._lock:
            payload = self._review_payload
            evt = self._review_evt
            result = self._review_result
        if not payload or not evt or result is None:
            return {'ok': False}
        if approved and edited_vi is not None:
            dest = Path(payload['dest'])
            rows = Pipeline._read_rows(dest / 'transcript.json')
            updated = [
                Segment(
                    r.start,
                    r.end,
                    r.zh,
                    str(edited_vi[i]).strip() if i < len(edited_vi) else r.vi,
                )
                for i, r in enumerate(rows)
            ]
            Pipeline.save_translated(dest, updated)
            self._append_dub_log(f'Đã lưu {len(updated)} dòng phụ đề đã chỉnh sửa — tiếp tục lồng tiếng…', 'ok')
        result['approved'] = bool(approved)
        evt.set()
        self._bump()
        return {'ok': True}

    def start_dub(self) -> dict[str, Any]:
        with self._lock:
            if self.dub_busy or self.preview_busy:
                raise RuntimeError('Đang có tiến trình xử lý đang chạy.')
            sources, opts = self._build_video_options()
            self.dub_stop.clear()
            self.dub_busy = True
            self.dub_progress = 0.0
            self.dub_step = 0
            self.dub_failed = False
            self.last_output_dir = None
            self.dub_status = 'Đang khởi động xử lý…'
            self._bump()
        kwargs = {'review_request': self._request_subtitle_review} if opts.get('review_subtitles') else {}
        t = threading.Thread(
            target=run_batch,
            args=(sources, opts, self.dub_stop, self._emit_dub),
            kwargs=kwargs,
            daemon=True,
        )
        self.dub_worker = t
        t.start()
        return {'started': True, 'count': len(sources)}

    def start_voice_preview(self) -> dict[str, Any]:
        with self._lock:
            if self.dub_busy or self.preview_busy:
                raise RuntimeError('Đang có tiến trình xử lý đang chạy.')
            vopts = self._build_voice_options()
            self.dub_stop.clear()
            self.dub_busy = True
            self.preview_busy = True
            self.dub_status = 'Đang chuẩn bị giọng nghe thử…'
            self._bump()
        cfg = Config(source='', output=DATA, **vopts)
        t = threading.Thread(
            target=run_voice_preview,
            args=(cfg, self.dub_stop, self._emit_dub),
            daemon=True,
        )
        self.dub_worker = t
        t.start()
        return {'started': True}

    def cancel_dub(self) -> dict[str, Any]:
        self.dub_stop.set()
        with self._lock:
            self.dub_status = 'Đang dừng tác vụ…'
            evt = self._review_evt
            res = self._review_result
            self._bump()
        if evt is not None and res is not None:
            res['approved'] = False
            evt.set()
        return {'cancelled': True}

    def test_translator(self) -> dict[str, Any]:
        s = self.settings
        prov = str(s.get('translator', 'gemini'))
        pcfg = s.get('providers', {}).get(prov, PROVIDER_DEFAULTS[prov])
        api_key = str(pcfg.get('api_key', '')).strip()
        if prov in ('gemini', 'openai') and not api_key:
            raise ValueError(f'Chưa nhập API Key cho {TRANSLATOR_LABELS.get(prov, prov)}.')
        msg = test_translator_connection(
            prov,
            model=str(pcfg.get('model', '')).strip(),
            base_url=str(pcfg.get('base_url', '')).strip(),
            api_key=api_key,
            style=str(s.get('translator_style', 'movie')),
        )
        self._append_dub_log(msg.replace('\n', ' · '), 'ok')
        return {'ok': True, 'message': msg}

    def delete_series(self, name: str) -> dict[str, Any]:
        if name.strip():
            delete_series_memory(name.strip())
        self._bump(series=True)
        self.update_settings({'translator_series': ''})
        return {'ok': True, 'series_names': self._get_series_names()}

    # -------------------- TEXT-TO-VIDEO STORYBOARD --------------------
    def _append_t2v_log(self, msg: str) -> None:
        with self._lock:
            self.t2v_logs.append(str(msg).rstrip())
            self._bump()

    def sync_t2v_board(self, payload: dict[str, Any]) -> None:
        with self._lock:
            if 'source_url' in payload:
                self.t2v_source_url = str(payload['source_url'] or '')
            if 'characters' in payload:
                self.t2v_characters = str(payload['characters'] or '')
            if isinstance(payload.get('scenes'), list):
                default_dur = int(self.t2v_settings.get('duration', 8) or 8)
                new_cards: list[SceneCard] = []
                for idx, raw in enumerate(payload['scenes']):
                    prev = self.t2v_scenes[idx] if idx < len(self.t2v_scenes) else None
                    try:
                        sc_dur = max(3, min(30, int(raw.get('duration') or (prev.duration if prev else default_dur))))
                    except (TypeError, ValueError):
                        sc_dur = prev.duration if prev else default_dur
                    new_cards.append(SceneCard(
                        title=str(raw.get('title') or f'SCENE {idx + 1}'),
                        prompt=str(raw.get('prompt') or ''),
                        narration=str(raw.get('narration') or ''),
                        voice_direction=str(raw.get('voice_direction') if 'voice_direction' in raw else (prev.voice_direction if prev else '')),
                        duration=sc_dur,
                        video_path=str(raw.get('video_path') if 'video_path' in raw else (prev.video_path if prev else '')),
                        status=str(raw.get('status') if 'status' in raw else (prev.status if prev else 'Chưa chạy')),
                        error=str(raw.get('error') if 'error' in raw else (prev.error if prev else '')),
                    ))
                self.t2v_scenes = new_cards
            self._bump()

    def t2v_add_scene(self) -> dict[str, Any]:
        with self._lock:
            idx = len(self.t2v_scenes) + 1
            dur = int(self.t2v_settings.get('duration', 8) or 8)
            self.t2v_scenes.append(SceneCard(title=f'SCENE {idx}', prompt='', narration='', duration=dur))
            self._bump()
            return {'scenes': self._serialize_scenes()}

    def t2v_delete_scene(self, idx: int) -> dict[str, Any]:
        with self._lock:
            if 0 <= idx < len(self.t2v_scenes):
                self.t2v_scenes.pop(idx)
                self._bump()
            return {'scenes': self._serialize_scenes()}

    def t2v_move_scene(self, idx: int, delta: int) -> dict[str, Any]:
        with self._lock:
            dst = idx + delta
            if 0 <= idx < len(self.t2v_scenes) and 0 <= dst < len(self.t2v_scenes):
                self.t2v_scenes[idx], self.t2v_scenes[dst] = self.t2v_scenes[dst], self.t2v_scenes[idx]
                self._bump()
            return {'scenes': self._serialize_scenes()}

    def t2v_clear_scenes(self) -> dict[str, Any]:
        with self._lock:
            self.t2v_scenes.clear()
            self.t2v_characters = ''
            self.t2v_last_merged = None
            self.t2v_failed = False
            self._bump()
            return {'scenes': []}

    def t2v_copy_scene_prompt(self, idx: int) -> dict[str, Any]:
        with self._lock:
            if not (0 <= idx < len(self.t2v_scenes)):
                raise ValueError('Cảnh không tồn tại.')
            card = self.t2v_scenes[idx]
            ts = self.t2v_settings
            inc_voice = bool(ts.get('native_voice_prompt', True))
            dur = max(3, min(30, int(card.duration or ts.get('duration', 8) or 8)))
            text = format_scene_prompt_for_web(
                card,
                characters=self.t2v_characters,
                prefix=str(ts.get('prefix', '')).strip(),
                aspect_ratio=str(ts.get('aspect_ratio', '16:9')),
                duration=dur,
                include_voice=inc_voice,
            )
            copy_audit = audit_director_prompt(text, narration=card.narration, duration=dur, include_voice=inc_voice)
        _clipboard_set(text)
        mode_note = 'Chuẩn Đạo diễn 10 mục + Giọng Việt & SFX' if inc_voice else 'Chuẩn Đạo diễn 10 mục (Hình ảnh thuần — lồng tiếng DoRa)'
        self._append_t2v_log(f'📋 Đã copy prompt Cảnh {idx + 1} ({mode_note} · {copy_audit["sections_found"]}/10 mục) — dán thẳng sang muse.ai / Flow!')
        return {'text': text, 'include_voice': inc_voice, 'audit': copy_audit}

    def t2v_assign_clip(self, idx: int, clip_path: str) -> dict[str, Any]:
        p = Path(clip_path).expanduser().resolve()
        if not p.is_file():
            raise ValueError(f'Không tìm thấy tệp clip: {p}')
        with self._lock:
            if not (0 <= idx < len(self.t2v_scenes)):
                raise ValueError('Cảnh không tồn tại.')
            card = self.t2v_scenes[idx]
            card.video_path = str(p)
            card.status = '✓ Đã nạp clip'
            card.error = ''
        self._append_t2v_log(f'✓ Đã nạp clip cho Cảnh {idx + 1}: {p.name}')
        return {'scenes': self._serialize_scenes()}

    def t2v_import_clips_batch(self, paths: list[str]) -> dict[str, Any]:
        file_paths = [Path(p) for p in paths if Path(p).is_file()]
        if not file_paths:
            raise ValueError('Chưa chọn tệp clip video nào hợp lệ.')
        with self._lock:
            dur = int(self.t2v_settings.get('duration', 8) or 8)
            if not self.t2v_scenes:
                for i in range(len(file_paths)):
                    self.t2v_scenes.append(SceneCard(title=f'SCENE {i + 1}', prompt='', narration='', duration=dur))
            assignments, extra, _ordered = match_clips_to_scenes(file_paths, scene_count=len(self.t2v_scenes))
            for idx, clip in assignments.items():
                self.t2v_scenes[idx].video_path = str(clip.resolve())
                self.t2v_scenes[idx].status = '✓ Đã nạp clip'
                self.t2v_scenes[idx].error = ''
            for clip in extra:
                idx = len(self.t2v_scenes) + 1
                self.t2v_scenes.append(SceneCard(
                    title=f'SCENE {idx}',
                    prompt='',
                    narration='',
                    duration=dur,
                    video_path=str(clip.resolve()),
                    status='✓ Đã nạp clip',
                ))
            total_matched = len(assignments) + len(extra)
        self._append_t2v_log(f'✓ Đã tự động khớp & nạp {total_matched} clip vào bảng kịch bản.')
        return {'matched': total_matched, 'scenes': self._serialize_scenes()}

    def t2v_import_txt(self, path: str) -> dict[str, Any]:
        text = Path(path).read_text(encoding='utf-8-sig')
        dur = int(self.t2v_settings.get('duration', 8) or 8)
        chars, scenes = parse_prompt_txt(text, default_duration=dur)
        with self._lock:
            if chars:
                self.t2v_characters = chars
            self.t2v_scenes = scenes
        self._append_t2v_log(f'Đã nạp {len(scenes)} cảnh từ {Path(path).name}.')
        return {'count': len(scenes), 'scenes': self._serialize_scenes(), 'characters': self.t2v_characters}

    def t2v_export_txt(self, path: str, *, clean_only: bool = False) -> dict[str, Any]:
        with self._lock:
            ts = self.t2v_settings
            if clean_only:
                content = export_clean_prompts_txt(
                    self.t2v_characters,
                    self.t2v_scenes,
                    prefix=str(ts.get('prefix', '')).strip(),
                    aspect_ratio=str(ts.get('aspect_ratio', '16:9')),
                    include_voice=bool(ts.get('native_voice_prompt', True)),
                )
            else:
                content = export_prompt_txt(self.t2v_characters, self.t2v_scenes)
        out = Path(path)
        out.write_text(content, encoding='utf-8')
        _clipboard_set(content)
        self._append_t2v_log(f'✓ Đã xuất {out.name} (đồng thời copy vào clipboard).')
        return {'path': str(out)}

    def t2v_save_project_file(self, path: str) -> dict[str, Any]:
        with self._lock:
            ts = self.t2v_settings
            proj = StoryboardProject(
                source_title=self.t2v_source_title or 'DoRa Storyboard',
                source_url=self.t2v_source_url,
                visual_style=str(ts.get('visual_style', 'cinematic')),
                provider=str(ts.get('provider', 'gemini_omni')),
                aspect_ratio=str(ts.get('aspect_ratio', '16:9')),
                duration=int(ts.get('duration', 8)),
                resolution=str(ts.get('resolution', '720p')),
                prefix=str(ts.get('prefix', '')),
                characters=self.t2v_characters,
                auto_merge=bool(ts.get('auto_merge', True)),
                add_narration=bool(ts.get('add_narration', True)),
                burn_subtitles=bool(ts.get('burn_subtitles', True)),
                native_voice_prompt=bool(ts.get('native_voice_prompt', True)),
                orig_audio_vol=float(ts.get('orig_audio_vol', 0.25)),
                scenes=list(self.t2v_scenes),
            )
        save_t2v_project(Path(path), proj)
        self._append_t2v_log(f'✓ Đã lưu dự án: {Path(path).name}')
        return {'path': str(path)}

    def t2v_load_project_file(self, path: str) -> dict[str, Any]:
        proj = load_t2v_project(Path(path))
        with self._lock:
            self.t2v_source_title = proj.source_title
            self.t2v_source_url = proj.source_url
            self.t2v_characters = proj.characters
            self.t2v_scenes = list(proj.scenes)
        self.update_t2v_settings({
            'visual_style': proj.visual_style,
            'provider': proj.provider,
            'aspect_ratio': proj.aspect_ratio,
            'duration': proj.duration,
            'resolution': proj.resolution,
            'prefix': proj.prefix,
            'auto_merge': proj.auto_merge,
            'add_narration': proj.add_narration,
            'burn_subtitles': proj.burn_subtitles,
            'native_voice_prompt': proj.native_voice_prompt,
            'orig_audio_vol': proj.orig_audio_vol,
        })
        self._append_t2v_log(f'✓ Đã mở dự án {Path(path).name} ({len(proj.scenes)} cảnh).')
        return {'count': len(proj.scenes)}

    def _resolve_script_llm(self) -> tuple[str, str, str, str]:
        s = self.settings
        prov = str(s.get('translator', 'gemini'))
        if prov == 'marian':
            for alt in ('gemini', 'openai', 'ollama'):
                pc = s.get('providers', {}).get(alt, {})
                if alt == 'ollama' or str(pc.get('api_key', '')).strip():
                    prov = alt
                    break
        if prov == 'marian':
            raise ValueError('Hãy nhập API Key Gemini (miễn phí) hoặc Groq/Ollama trong mục "AI & Xuất Video → Bộ dịch AI" để AI chia cảnh.')
        pcfg = s.get('providers', {}).get(prov, PROVIDER_DEFAULTS[prov])
        api_key = str(pcfg.get('api_key', '')).strip()
        if prov in ('gemini', 'openai') and not api_key:
            raise ValueError(f'Chưa nhập API Key cho {TRANSLATOR_LABELS.get(prov, prov)}.')
        return prov, str(pcfg.get('model', '')).strip(), str(pcfg.get('base_url', '')).strip(), api_key

    def t2v_start_read_script(self) -> dict[str, Any]:
        with self._lock:
            if self.t2v_busy:
                raise RuntimeError('Đang có tác vụ Text → Video AI đang chạy.')
            source = extract_source(self.t2v_source_url)
            if not source:
                raise ValueError('Hãy dán link YouTube hoặc chọn file video trước khi đọc kịch bản.')
            llm_prov, llm_model, llm_url, llm_key = self._resolve_script_llm()
            gem_cfg = self.settings.get('providers', {}).get('gemini', {})
            gem_key = llm_key if llm_prov == 'gemini' else str(gem_cfg.get('api_key', '')).strip()
            gem_model = llm_model if llm_prov == 'gemini' else str(gem_cfg.get('model', '')).strip()
            ts = dict(self.t2v_settings)
            cookies_text = str(self.settings.get('cookies', '')).strip()
            cookies_path = Path(cookies_text).expanduser() if cookies_text else None
            whisper_model = str(self.settings.get('whisper', 'small'))
            self.t2v_stop.clear()
            self.t2v_busy = True
            self.t2v_failed = False
            self.t2v_progress = 8.0
            self.t2v_status = 'Đang đọc kịch bản từ nguồn…'
            self._bump()

        def _on_prog(pct: float, msg: str) -> None:
            with self._lock:
                self.t2v_progress = max(0.0, min(100.0, float(pct)))
                if msg:
                    self.t2v_status = msg
                self._bump()

        def job():
            try:
                title, chars, scenes = build_storyboard_from_source(
                    source,
                    cookies_file=cookies_path,
                    whisper_model=whisper_model,
                    scene_count=str(ts.get('scene_count', 'Tự động')),
                    visual_style=str(ts.get('visual_style', 'cinematic')),
                    aspect_ratio=str(ts.get('aspect_ratio', '16:9')),
                    target_duration=int(ts.get('duration', 8) or 8),
                    native_voice=bool(ts.get('native_voice_prompt', True)),
                    llm_provider=llm_prov,
                    llm_model=llm_model,
                    llm_base_url=llm_url,
                    llm_api_key=llm_key,
                    gemini_fallback_model=gem_model,
                    gemini_fallback_api_key=gem_key,
                    stop=self.t2v_stop,
                    log=self._append_t2v_log,
                    progress=_on_prog,
                )
                with self._lock:
                    self.t2v_source_title = title
                    self.t2v_characters = chars
                    self.t2v_scenes = list(scenes)
                    self.t2v_last_merged = None
                    self.t2v_failed = False
                    self.t2v_progress = 100.0
                    passed_cnt = sum(
                        1 for sc in scenes
                        if audit_director_prompt(
                            sc.prompt,
                            narration=sc.narration,
                            duration=int(sc.duration or 8),
                            include_voice=bool(ts.get('native_voice_prompt', True)),
                        )['passed']
                    )
                    self.t2v_status = f'✓ Đã biên đạo {len(scenes)} cảnh chuẩn Đạo diễn 10 mục ({passed_cnt}/{len(scenes)} đạt chuẩn) từ "{title[:36]}" — Copy thẳng sang muse.ai!'
                    self._bump()
            except Cancelled as exc:
                with self._lock:
                    self.t2v_progress = 0.0
                    self.t2v_failed = False
                    self.t2v_status = str(exc)
                    self._bump()
            except Exception as exc:
                err_txt = str(exc).strip()
                with self._lock:
                    self.t2v_progress = 0.0
                    self.t2v_failed = True
                    self.t2v_status = f'Lỗi: {err_txt[:220]}'
                    self._bump()
                self._append_t2v_log(f'Lỗi đọc kịch bản: {err_txt}')
            finally:
                with self._lock:
                    self.t2v_busy = False
                    self._bump()

        t = threading.Thread(target=job, daemon=True)
        self.t2v_worker = t
        t.start()
        return {'started': True}

    def t2v_start_enhance(self, indices: list[int] | None = None) -> dict[str, Any]:
        with self._lock:
            if self.t2v_busy:
                raise RuntimeError('Đang có tác vụ Text → Video AI đang chạy.')
            if not self.t2v_scenes:
                raise ValueError('Chưa có cảnh nào trên Storyboard để chuốt kịch bản Đạo diễn.')
            llm_prov, llm_model, llm_url, llm_key = self._resolve_script_llm()
            ts = dict(self.t2v_settings)
            chars_snap = self.t2v_characters
            scenes_snap = [SceneCard.from_dict(s.to_dict()) for s in self.t2v_scenes]
            target_idxs = (
                [int(i) for i in indices if 0 <= int(i) < len(scenes_snap)]
                if indices is not None
                else None
            )
            count_lbl = len(target_idxs) if target_idxs is not None else len(scenes_snap)
            self.t2v_stop.clear()
            self.t2v_busy = True
            self.t2v_failed = False
            self.t2v_progress = 20.0
            self.t2v_status = f'AI Đạo diễn đang chuốt chuẩn 10 mục & kiểm định 11 tiêu chí cho {count_lbl} cảnh…'
            self._bump()

        def job():
            try:
                new_chars, updated_scenes = enhance_scenes_with_director_ai(
                    chars_snap,
                    scenes_snap,
                    indices=target_idxs,
                    visual_style=str(ts.get('visual_style', 'cinematic')),
                    aspect_ratio=str(ts.get('aspect_ratio', '16:9')),
                    target_duration=int(ts.get('duration', 8) or 8),
                    native_voice=bool(ts.get('native_voice_prompt', True)),
                    llm_provider=llm_prov,
                    llm_model=llm_model,
                    llm_base_url=llm_url,
                    llm_api_key=llm_key,
                    stop=self.t2v_stop,
                    log=self._append_t2v_log,
                )
                with self._lock:
                    self.t2v_characters = new_chars
                    self.t2v_scenes = updated_scenes
                    self.t2v_failed = False
                    self.t2v_progress = 100.0
                    self.t2v_status = f'✓ Đã chuốt xong {count_lbl} cảnh chuẩn Đạo diễn 10 mục cho Muse AI!'
                    self._bump()
            except Cancelled as exc:
                with self._lock:
                    self.t2v_progress = 0.0
                    self.t2v_failed = False
                    self.t2v_status = str(exc)
                    self._bump()
            except Exception as exc:
                err_txt = str(exc).strip()
                with self._lock:
                    self.t2v_progress = 0.0
                    self.t2v_failed = True
                    self.t2v_status = f'Lỗi chuốt kịch bản: {err_txt[:220]}'
                    self._bump()
                self._append_t2v_log(f'Lỗi chuốt kịch bản Đạo diễn: {err_txt}')
            finally:
                with self._lock:
                    self.t2v_busy = False
                    self._bump()

        t = threading.Thread(target=job, daemon=True)
        self.t2v_worker = t
        t.start()
        return {'started': True}

    def t2v_start_generate(self, indices: list[int] | None = None, *, auto_merge: bool | None = None) -> dict[str, Any]:
        with self._lock:
            if self.t2v_busy:
                raise RuntimeError('Đang có tác vụ Text → Video AI đang chạy.')
            if not self.t2v_scenes:
                raise ValueError('Chưa có cảnh nào trong Storyboard.')
            ts = dict(self.t2v_settings)
            prov = str(ts.get('provider', 'gemini_omni'))
            pcfg = ts.get('providers', {}).get(prov, T2V_PROVIDER_DEFAULTS.get(prov, {}))
            api_key = str(pcfg.get('api_key', '')).strip()
            if not api_key and prov in ('gemini_omni', 'gemini_storyboard'):
                api_key = str(self.settings.get('providers', {}).get('gemini', {}).get('api_key', '')).strip()
            if prov != 'pollinations' and not api_key:
                raise ValueError(f'Chưa nhập API Key cho {T2V_PROVIDER_LABELS.get(prov, prov)} (hoặc dùng nút Copy sang muse.ai 0đ).')
            if indices is None:
                target_idxs = [
                    i for i, sc in enumerate(self.t2v_scenes)
                    if not (sc.video_path and Path(sc.video_path).is_file())
                ]
                if not target_idxs:
                    target_idxs = list(range(len(self.t2v_scenes)))
            else:
                target_idxs = [i for i in indices if 0 <= i < len(self.t2v_scenes)]
            if not target_idxs:
                raise ValueError('Không có cảnh hợp lệ để tạo.')
            out_root = Path(str(ts.get('output') or self.settings.get('output') or (Path.home() / 'DoRaStudio' / 'TextToVideo'))).expanduser()
            do_merge = bool(ts.get('auto_merge', True)) if auto_merge is None else bool(auto_merge)
            voice_opts = self._build_voice_options() if ts.get('add_narration', True) else None
            hw_encode = bool(self.settings.get('hw_encode', True))
            self.t2v_stop.clear()
            self.t2v_busy = True
            self.t2v_failed = False
            self.t2v_progress = 2.0
            self.t2v_status = f'Đang tạo {len(target_idxs)} cảnh bằng {T2V_PROVIDER_LABELS.get(prov, prov)}…'
            self._bump()

        def job():
            run_dir = out_root / f'Storyboard_{time.strftime("%Y%m%d_%H%M%S")}'
            clips_dir = run_dir / 'clips'
            clips_dir.mkdir(parents=True, exist_ok=True)
            with self._lock:
                self.t2v_last_dir = run_dir
                self._bump()
            try:
                total = len(target_idxs)
                for pos, idx in enumerate(target_idxs, 1):
                    if self.t2v_stop.is_set():
                        raise Cancelled('Đã dừng tạo video AI.')
                    with self._lock:
                        card = self.t2v_scenes[idx]
                        card.status = 'Đang tạo…'
                        card.error = ''
                        chars = self.t2v_characters
                        self.t2v_status = f'Đang tạo Cảnh {idx + 1} ({pos}/{total})…'
                        self._bump()
                    dst = clips_dir / f'scene_{idx + 1:02d}.mp4'
                    try:
                        out_clip = generate_scene_video(
                            card,
                            dst,
                            provider=prov,
                            model=str(pcfg.get('model', '')).strip(),
                            api_key=api_key,
                            characters=chars,
                            prefix=str(ts.get('prefix', '')).strip(),
                            aspect_ratio=str(ts.get('aspect_ratio', '16:9')),
                            duration=int(card.duration or ts.get('duration', 6)),
                            resolution=str(ts.get('resolution', '720p')),
                            motion_index=idx,
                            hw_encode=hw_encode,
                            stop=self.t2v_stop,
                            log=self._append_t2v_log,
                        )
                    except Exception as exc:
                        with self._lock:
                            self.t2v_scenes[idx].status = '✕ Lỗi'
                            self.t2v_scenes[idx].error = str(exc)
                            self._bump()
                        self._append_t2v_log(f'✕ Cảnh {idx + 1} lỗi: {exc}')
                    else:
                        with self._lock:
                            self.t2v_scenes[idx].video_path = str(out_clip)
                            self.t2v_scenes[idx].status = '✓ Hoàn tất'
                            self.t2v_scenes[idx].error = ''
                            self._bump()
                    with self._lock:
                        self.t2v_progress = round(pos * (80.0 if do_merge else 100.0) / max(1, total), 1)
                        self._bump()

                if do_merge and not self.t2v_stop.is_set():
                    self._run_merge_inner(run_dir, ts, voice_opts)
                else:
                    with self._lock:
                        self.t2v_progress = 100.0
                        self.t2v_status = '✓ Đã tạo xong các cảnh!'
                        self._bump()
            except Cancelled as exc:
                with self._lock:
                    self.t2v_progress = 0.0
                    self.t2v_status = str(exc)
                    self._bump()
            except Exception as exc:
                with self._lock:
                    self.t2v_progress = 0.0
                    self.t2v_failed = True
                    self.t2v_status = f'Lỗi: {str(exc)[:220]}'
                    self._bump()
                self._append_t2v_log(f'Lỗi tạo video: {exc}')
            finally:
                with self._lock:
                    self.t2v_busy = False
                    self._bump()

        t = threading.Thread(target=job, daemon=True)
        self.t2v_worker = t
        t.start()
        return {'started': True}

    def _run_merge_inner(self, run_dir: Path, ts: dict[str, Any], voice_opts: dict[str, Any] | None) -> None:
        with self._lock:
            ready = [s for s in self.t2v_scenes if s.video_path and Path(s.video_path).is_file()]
            hw_encode = bool(self.settings.get('hw_encode', True))
            self.t2v_status = f'Đang ghép {len(ready)} cảnh + lồng tiếng & phụ đề…'
            self.t2v_progress = max(self.t2v_progress, 82.0)
            self._bump()
        if not ready:
            raise ValueError('Chưa có cảnh nào có clip video hợp lệ để ghép.')
        final_mp4 = run_dir / 'final_merged.mp4'

        def _on_merge_prog(p: float):
            with self._lock:
                self.t2v_progress = round(82.0 + max(0.0, min(100.0, float(p))) * 0.18, 1)
                self._bump()

        res = merge_storyboard_video(
            ready,
            final_mp4,
            aspect_ratio=str(ts.get('aspect_ratio', '16:9')),
            resolution=str(ts.get('resolution', '720p')),
            hw_encode=hw_encode,
            add_narration=bool(ts.get('add_narration', True)),
            burn_subtitles=bool(ts.get('burn_subtitles', True)),
            orig_audio_vol=float(ts.get('orig_audio_vol', 0.25)),
            tts_opts=voice_opts,
            stop=self.t2v_stop,
            log=self._append_t2v_log,
            progress=_on_merge_prog,
        )
        merged_path = Path(res['video'])
        try:
            record(self.t2v_source_title or f'Storyboard ({len(ready)} cảnh)', 'Hoàn tất', merged_path.parent)
        except Exception:
            pass
        with self._lock:
            self.t2v_last_merged = merged_path
            self.t2v_last_dir = merged_path.parent
            self.t2v_failed = False
            self.t2v_progress = 100.0
            self.t2v_status = f'✓ Đã xuất xong video ghép: {merged_path.name}!'
            self._bump()
        self._append_t2v_log(f'✓ Hoàn tất xuất MP4: {merged_path}')

    def t2v_start_merge(self) -> dict[str, Any]:
        with self._lock:
            if self.t2v_busy:
                raise RuntimeError('Đang có tác vụ Text → Video AI đang chạy.')
            ready = [s for s in self.t2v_scenes if s.video_path and Path(s.video_path).is_file()]
            if not ready:
                raise ValueError('Chưa có clip nào được nạp. Hãy bấm "Nạp clip về" hoặc chọn clip cho từng cảnh trước.')
            ts = dict(self.t2v_settings)
            voice_opts = self._build_voice_options() if ts.get('add_narration', True) else None
            out_root = Path(str(ts.get('output') or self.settings.get('output') or (Path.home() / 'DoRaStudio' / 'TextToVideo'))).expanduser()
            self.t2v_stop.clear()
            self.t2v_busy = True
            self.t2v_failed = False
            self.t2v_progress = 10.0
            self.t2v_status = f'Đang chuẩn bị ghép {len(ready)} cảnh…'
            self._bump()

        def job():
            run_dir = out_root / f'Storyboard_{time.strftime("%Y%m%d_%H%M%S")}'
            run_dir.mkdir(parents=True, exist_ok=True)
            try:
                self._run_merge_inner(run_dir, ts, voice_opts)
            except Cancelled as exc:
                with self._lock:
                    self.t2v_progress = 0.0
                    self.t2v_status = str(exc)
                    self._bump()
            except Exception as exc:
                with self._lock:
                    self.t2v_progress = 0.0
                    self.t2v_failed = True
                    self.t2v_status = f'Lỗi ghép MP4: {str(exc)[:220]}'
                    self._bump()
                self._append_t2v_log(f'Lỗi ghép MP4: {exc}')
            finally:
                with self._lock:
                    self.t2v_busy = False
                    self._bump()

        t = threading.Thread(target=job, daemon=True)
        self.t2v_worker = t
        t.start()
        return {'started': True}

    def t2v_cancel(self) -> dict[str, Any]:
        self.t2v_stop.set()
        with self._lock:
            self.t2v_status = 'Đang dừng tác vụ Text → Video AI…'
            self._bump()
        return {'cancelled': True}

    # -------------------- HISTORY, FOLDERS & MEDIA --------------------
    def _resolve_last_dub_video(self) -> Path | None:
        if not self.last_output_dir:
            return None
        for name in ('video_vi_sub.mp4', 'video_vi_clean.mp4'):
            cand = self.last_output_dir / name
            if cand.is_file():
                return cand
        return None

    def _resolve_last_t2v_video(self) -> Path | None:
        if self.t2v_last_merged and self.t2v_last_merged.is_file():
            return self.t2v_last_merged
        for sc in self.t2v_scenes:
            if sc.video_path and Path(sc.video_path).is_file():
                return Path(sc.video_path)
        return None

    def list_history(self, query: str = '') -> list[dict[str, Any]]:
        try:
            with connect_history(timeout=0.2) as db:
                rows = db.execute(
                    "SELECT id, created, status, source, COALESCE(output,'') FROM jobs ORDER BY id DESC LIMIT 200"
                ).fetchall()
        except (sqlite3.Error, OSError):
            return []
        q = query.strip().lower()
        out = []
        for rid, created, status, source, folder_str in rows:
            if q and q not in f'{created} {status} {source} {folder_str}'.lower():
                continue
            folder = Path(folder_str) if folder_str else None
            video_file = None
            if folder and folder.is_dir():
                for name in ('video_vi_sub.mp4', 'video_vi_clean.mp4', 'final_merged.mp4'):
                    if (folder / name).is_file():
                        video_file = folder / name
                        break
            out.append({
                'id': rid,
                'created': created,
                'status': status,
                'source': source,
                'folder': folder_str,
                'folder_exists': bool(folder and folder.exists()),
                'video_path': str(video_file) if video_file else '',
                'video_url': self.media_url(video_file) if video_file else '',
            })
        return out

    def open_folder(self, kind: str = 'dub', explicit_path: str = '') -> dict[str, Any]:
        if explicit_path:
            p = Path(explicit_path).expanduser()
        elif kind == 'data':
            p = DATA
        elif kind == 't2v':
            p = self.t2v_last_dir or Path(str(self.t2v_settings.get('output') or (Path.home() / 'DoRaStudio' / 'TextToVideo'))).expanduser()
        else:
            p = self.last_output_dir or Path(str(self.settings.get('output') or (Path.home() / 'DoRaStudio'))).expanduser()
        p.mkdir(parents=True, exist_ok=True)
        open_path(p)
        return {'opened': str(p)}

    def open_external_file(self, path_str: str) -> dict[str, Any]:
        p = Path(path_str).expanduser()
        if not p.exists():
            raise FileNotFoundError(f'Không tìm thấy tệp: {p}')
        open_path(p)
        return {'opened': str(p)}

    def open_web_url(self, url: str) -> dict[str, Any]:
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme not in ('http', 'https'):
            raise ValueError('URL không hợp lệ.')
        webbrowser.open(url)
        return {'opened': url}

    # -------------------- NATIVE FILE DIALOGS --------------------
    def pick_dialog(self, mode: str, *, title: str = '', filetypes: list[tuple[str, str]] | None = None, default_name: str = '') -> list[str]:
        """Open native OS file/folder dialog via pywebview (preferred) or tkinter fallback."""
        win = self._window
        if win is not None:
            try:
                import webview
                fd = getattr(webview, 'FileDialog', None)
                d_folder = getattr(fd, 'FOLDER', None) or getattr(webview, 'FOLDER_DIALOG', 20)
                d_save = getattr(fd, 'SAVE', None) or getattr(webview, 'SAVE_DIALOG', 30)
                d_open = getattr(fd, 'OPEN', None) or getattr(webview, 'OPEN_DIALOG', 10)
                ft_tuple = tuple(f'{lbl} ({pat.replace(" ", ";")})' for lbl, pat in (filetypes or [('Tất cả', '*.*')]))
                if mode == 'dir':
                    res = win.create_file_dialog(d_folder)
                elif mode == 'save':
                    res = win.create_file_dialog(d_save, save_filename=default_name or 'storyboard.txt', file_types=ft_tuple)
                elif mode == 'open_multi':
                    res = win.create_file_dialog(d_open, allow_multiple=True, file_types=ft_tuple)
                else:
                    res = win.create_file_dialog(d_open, allow_multiple=False, file_types=ft_tuple)
                if not res:
                    return []
                if isinstance(res, str):
                    return [res]
                return [str(x) for x in res if x]
            except Exception:
                pass
        try:
            from tkinter import Tk, filedialog
            r = Tk()
            r.withdraw()
            try:
                fts = filetypes or [('Tất cả', '*.*')]
                if mode == 'dir':
                    p = filedialog.askdirectory(title=title or 'Chọn thư mục')
                    return [p] if p else []
                if mode == 'save':
                    p = filedialog.asksaveasfilename(title=title or 'Lưu tệp', initialfile=default_name, filetypes=fts)
                    return [p] if p else []
                if mode == 'open_multi':
                    ps = filedialog.askopenfilenames(title=title or 'Chọn tệp', filetypes=fts)
                    return list(ps) if ps else []
                p = filedialog.askopenfilename(title=title or 'Chọn tệp', filetypes=fts)
                return [p] if p else []
            finally:
                r.destroy()
        except Exception:
            return []

    # -------------------- TWO-TIER IN-APP UPDATER --------------------
    def _delayed_auto_update_check(self) -> None:
        time.sleep(2.5)
        try:
            self.check_updates_now(manual=False)
        except Exception:
            pass

    def check_updates_now(self, *, manual: bool = True) -> dict[str, Any]:
        if self.dub_busy or self.t2v_busy or self.update_busy:
            if manual:
                raise RuntimeError('Hãy đợi tác vụ hiện tại hoàn tất hoặc bấm Dừng trước khi cập nhật.')
            return {'available': None}
        info = check_for_update()
        with self._lock:
            self.update_info = info
            self.update_check_done = True
            self.update_error = ''
            self._bump()
        if info is None:
            return {'available': None, 'message': f'DoRa Studio v{APP_VERSION} đang là phiên bản mới nhất.'}
        return {
            'available': {
                'mode': info.mode,
                'current_version': info.current_version,
                'new_version': info.new_version,
                'size': info.size,
                'notes': info.notes,
            }
        }

    def start_update_apply(self) -> dict[str, Any]:
        with self._lock:
            info = self.update_info
            if not info:
                raise ValueError('Chưa có bản cập nhật nào để cài đặt.')
            if self.dub_busy or self.t2v_busy or self.update_busy:
                raise RuntimeError('Đang có tác vụ khác đang chạy.')
            self.update_busy = True
            self.update_progress = 0.0
            self.update_error = ''
            self.update_status = 'Đang tải bản vá nhanh…' if info.mode == 'patch' else 'Đang tải bộ cài cập nhật…'
            self._bump()

        def _prog(p: float):
            with self._lock:
                self.update_progress = max(0.0, min(100.0, float(p)))
                self._bump()

        def job():
            try:
                if info.mode == 'patch':
                    apply_code_patch(info, progress=_prog)
                    with self._lock:
                        self.update_status = f'✓ Đã cập nhật lên v{info.new_version}! Đang khởi động lại…'
                        self.update_progress = 100.0
                        self._bump()
                    relaunch_app()
                else:
                    exe = download_installer(info, progress=_prog)
                    with self._lock:
                        self.update_status = f'✓ Đã tải xong bộ cài v{info.new_version}! Đang mở trình cài đặt…'
                        self.update_progress = 100.0
                        self._bump()
                    launch_installer(exe)
                time.sleep(0.5)
                if self._window is not None:
                    try:
                        self._window.destroy()
                    except Exception:
                        pass
            except Exception as exc:
                with self._lock:
                    self.update_error = str(exc)
                    self.update_status = f'Lỗi cập nhật: {exc}'
                    self.update_busy = False
                    self._bump()

        threading.Thread(target=job, daemon=True).start()
        return {'started': True}

    def shutdown(self) -> None:
        self.dub_stop.set()
        self.t2v_stop.set()
        self.mic_abort()
        with self._lock:
            evt = self._review_evt
            res = self._review_result
        if evt is not None and res is not None:
            res['approved'] = False
            evt.set()
        try:
            save_settings(self.settings)
            save_t2v_settings(self.t2v_settings)
        except Exception:
            pass
        try:
            shutil.rmtree(self._preview_temp_dir, ignore_errors=True)
        except OSError:
            pass


def start_local_server(backend: DoRaBackend, html_provider) -> tuple[ThreadingHTTPServer, str]:
    """Start authenticated 127.0.0.1 loopback server serving the VIP PRO UI, JSON API, and Range media."""

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'
        disable_nagle_algorithm = True

        def setup(self) -> None:
            super().setup()
            try:
                self.connection.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass

        def address_string(self) -> str:
            return str(self.client_address[0])

        def log_message(self, fmt: str, *args: Any) -> None:
            return

        def _send_bytes(self, code: int, body: bytes, content_type: str, extra_headers: dict[str, str] | None = None):
            phrase = HTTPStatus(code).phrase if code in HTTPStatus._value2member_map_ else 'OK'
            lines = [
                f'HTTP/1.1 {int(code)} {phrase}',
                f'Content-Type: {content_type}',
                f'Content-Length: {len(body)}',
                'Cache-Control: no-store',
            ]
            if self.close_connection:
                lines.append('Connection: close')
            if extra_headers:
                for hk, hv in extra_headers.items():
                    lines.append(f'{hk}: {hv}')
            head = ('\r\n'.join(lines) + '\r\n\r\n').encode('latin-1')
            self.wfile.write(head + body)

        def _send_json(self, code: int, obj: Any):
            raw = json.dumps(obj, ensure_ascii=False).encode('utf-8')
            self._send_bytes(code, raw, 'application/json; charset=utf-8')

        def _check_auth(self, parsed) -> bool:
            hdr = self.headers.get('X-DoRa-Token', '')
            qs = urllib.parse.parse_qs(parsed.query)
            qtok = qs.get('token', [''])[0]
            return secrets.compare_digest(hdr or qtok, backend.token)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get('Content-Length') or 0)
            if length <= 0:
                return {}
            if length > 8 * 1024 * 1024:
                raise ValueError('Yêu cầu quá lớn.')
            raw = self.rfile.read(length)
            data = json.loads(raw.decode('utf-8'))
            return data if isinstance(data, dict) else {}

        def _serve_media(self, media_id: str):
            path = backend.resolve_media(media_id)
            if not path:
                self._send_json(HTTPStatus.NOT_FOUND, {'error': 'Tệp media không tồn tại.'})
                return
            size = path.stat().st_size
            ctype, _ = mimetypes.guess_type(str(path))
            if not ctype:
                ctype = 'video/mp4' if path.suffix.lower() == '.mp4' else 'application/octet-stream'
            rng = self.headers.get('Range', '')
            start, end = 0, size - 1
            status = HTTPStatus.OK
            if rng.startswith('bytes='):
                m = re.match(r'bytes=(\d*)-(\d*)', rng.strip())
                if m:
                    s_raw, e_raw = m.groups()
                    if s_raw:
                        start = int(s_raw)
                    if e_raw:
                        end = min(size - 1, int(e_raw))
                    if start > end or start >= size:
                        self.send_response(HTTPStatus.REQUESTED_RANGE_NOT_SATISFIABLE)
                        self.send_header('Content-Range', f'bytes */{size}')
                        self.send_header('Content-Length', '0')
                        self.end_headers()
                        return
                    status = HTTPStatus.PARTIAL_CONTENT
            length = max(0, end - start + 1)
            self.send_response(status)
            self.send_header('Content-Type', ctype)
            self.send_header('Accept-Ranges', 'bytes')
            self.send_header('Content-Length', str(length))
            if status == HTTPStatus.PARTIAL_CONTENT:
                self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
            self.end_headers()
            try:
                with path.open('rb') as f:
                    f.seek(start)
                    rem = length
                    while rem > 0:
                        chunk = f.read(min(131072, rem))
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                        rem -= len(chunk)
            except (BrokenPipeError, ConnectionResetError, OSError):
                pass

        def do_GET(self):
            parsed = urllib.parse.urlparse(self.path)
            if parsed.path == '/favicon.ico':
                svg = (
                    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32">'
                    b'<defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">'
                    b'<stop offset="0%" stop-color="#2563EB"/><stop offset="100%" stop-color="#38BDF8"/>'
                    b'</linearGradient></defs><rect width="32" height="32" rx="8" fill="url(#g)"/>'
                    b'<path d="M12 9v14l11-7z" fill="#fff"/></svg>'
                )
                self._send_bytes(HTTPStatus.OK, svg, 'image/svg+xml')
                return
            if parsed.path in ('/', '/index.html'):
                html = html_provider(backend.token)
                self._send_bytes(HTTPStatus.OK, html.encode('utf-8'), 'text/html; charset=utf-8')
                return
            if not self._check_auth(parsed):
                self.close_connection = True
                self._send_json(HTTPStatus.FORBIDDEN, {'error': 'Unauthorized'})
                return
            if parsed.path.startswith('/media/'):
                mid = parsed.path[len('/media/'):].strip('/')
                self._serve_media(mid)
                return
            try:
                if parsed.path == '/api/catalog':
                    self._send_json(HTTPStatus.OK, backend.get_catalog())
                elif parsed.path == '/api/state':
                    qs = urllib.parse.parse_qs(parsed.query)
                    rev_raw = qs.get('rev', [''])[0]
                    client_rev = int(rev_raw) if rev_raw.isdigit() else None
                    self._send_bytes(HTTPStatus.OK, backend.get_state_bytes(client_rev), 'application/json; charset=utf-8')
                elif parsed.path == '/api/history':
                    qs = urllib.parse.parse_qs(parsed.query)
                    q = qs.get('q', [''])[0]
                    self._send_json(HTTPStatus.OK, {'items': backend.list_history(q)})
                elif parsed.path == '/api/clipboard':
                    self._send_json(HTTPStatus.OK, {'text': _clipboard_get()})
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {'error': 'Not found'})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {'error': str(exc)})

        def do_POST(self):
            parsed = urllib.parse.urlparse(self.path)
            if not self._check_auth(parsed):
                try:
                    length = int(self.headers.get('Content-Length') or 0)
                    if 0 < length <= 65536:
                        self.rfile.read(length)
                except Exception:
                    pass
                self.close_connection = True
                self._send_json(HTTPStatus.FORBIDDEN, {'error': 'Unauthorized'})
                return
            try:
                body = self._read_json()
                p = parsed.path
                if p == '/api/settings':
                    s = backend.update_settings(body)
                    self._send_json(HTTPStatus.OK, {'settings': s, 'state': backend.get_state()})
                elif p == '/api/t2v/settings':
                    ts = backend.update_t2v_settings(body)
                    self._send_json(HTTPStatus.OK, {'t2v_settings': ts, 'state': backend.get_state()})
                elif p == '/api/preset':
                    s = backend.apply_preset(str(body.get('key', '')))
                    self._send_json(HTTPStatus.OK, {'settings': s, 'state': backend.get_state()})
                elif p == '/api/queue/add':
                    added = backend.add_sources(str(body.get('text', '')))
                    self._send_json(HTTPStatus.OK, {'added': added, 'state': backend.get_state()})
                elif p == '/api/queue/pick_files':
                    files = backend.pick_dialog(
                        'open_multi', title='Chọn file video nguồn',
                        filetypes=[('Video', '*.mp4 *.mkv *.mov *.avi *.webm *.flv *.m4v *.ts'), ('Tất cả', '*.*')],
                    )
                    added = backend.add_sources('\n'.join(files)) if files else []
                    self._send_json(HTTPStatus.OK, {'added': added, 'state': backend.get_state()})
                elif p == '/api/queue/remove':
                    backend.remove_source(str(body.get('id', '')))
                    self._send_json(HTTPStatus.OK, {'ok': True, 'state': backend.get_state()})
                elif p == '/api/queue/clear':
                    backend.clear_sources()
                    self._send_json(HTTPStatus.OK, {'ok': True, 'state': backend.get_state()})
                elif p == '/api/dub/start':
                    self._send_json(HTTPStatus.OK, backend.start_dub())
                elif p == '/api/dub/stop':
                    self._send_json(HTTPStatus.OK, backend.cancel_dub())
                elif p == '/api/dub/review':
                    self._send_json(HTTPStatus.OK, backend.submit_subtitle_review(
                        bool(body.get('approved', False)), body.get('rows')
                    ))
                elif p == '/api/voice/preview':
                    self._send_json(HTTPStatus.OK, backend.start_voice_preview())
                elif p == '/api/voice/import':
                    src_path = str(body.get('path', '')).strip()
                    if not src_path:
                        ext_pat = ' '.join(f'*{e}' for e in AUDIO_IMPORT_EXTS)
                        picked = backend.pick_dialog(
                            'open', title='Chọn file thu âm giọng mẫu (5–10 giây)',
                            filetypes=[('Âm thanh / Video', ext_pat), ('Tất cả', '*.*')],
                        )
                        if not picked:
                            self._send_json(HTTPStatus.OK, {'cancelled': True})
                            return
                        src_path = picked[0]
                    name = str(body.get('name', '')).strip() or Path(src_path).stem.replace('_', ' ').strip()[:40] or 'Giọng của tôi'
                    prof = backend.enroll_voice_from_path(src_path, name)
                    self._send_json(HTTPStatus.OK, {'profile': prof})
                elif p == '/api/voice/delete':
                    ok = backend.remove_custom_voice(str(body.get('code', '')))
                    self._send_json(HTTPStatus.OK, {'ok': ok})
                elif p == '/api/voice/mic/start':
                    self._send_json(HTTPStatus.OK, backend.mic_start())
                elif p == '/api/voice/mic/stop':
                    prof = backend.mic_stop_and_enroll(str(body.get('name', 'Giọng của tôi')))
                    self._send_json(HTTPStatus.OK, {'profile': prof})
                elif p == '/api/voice/mic/abort':
                    backend.mic_abort()
                    self._send_json(HTTPStatus.OK, {'ok': True})
                elif p == '/api/translator/test':
                    self._send_json(HTTPStatus.OK, backend.test_translator())
                elif p == '/api/translator/delete_series':
                    self._send_json(HTTPStatus.OK, backend.delete_series(str(body.get('name', ''))))
                elif p == '/api/t2v/sync':
                    backend.sync_t2v_board(body)
                    self._send_json(HTTPStatus.OK, {'ok': True})
                elif p == '/api/t2v/pick_source':
                    picked = backend.pick_dialog(
                        'open', title='Chọn file video mẫu',
                        filetypes=[('Video', '*.mp4 *.mkv *.mov *.avi *.webm'), ('Tất cả', '*.*')],
                    )
                    if picked:
                        backend.sync_t2v_board({'source_url': picked[0]})
                    self._send_json(HTTPStatus.OK, {'path': picked[0] if picked else ''})
                elif p == '/api/t2v/read_script':
                    if body:
                        backend.sync_t2v_board(body)
                    self._send_json(HTTPStatus.OK, backend.t2v_start_read_script())
                elif p == '/api/t2v/enhance':
                    idxs = body.get('indices') if isinstance(body, dict) else None
                    self._send_json(HTTPStatus.OK, backend.t2v_start_enhance(idxs))
                elif p == '/api/t2v/scene/add':
                    self._send_json(HTTPStatus.OK, backend.t2v_add_scene())
                elif p == '/api/t2v/scene/delete':
                    self._send_json(HTTPStatus.OK, backend.t2v_delete_scene(int(body.get('index', -1))))
                elif p == '/api/t2v/scene/move':
                    self._send_json(HTTPStatus.OK, backend.t2v_move_scene(int(body.get('index', -1)), int(body.get('delta', 0))))
                elif p == '/api/t2v/scene/copy':
                    self._send_json(HTTPStatus.OK, backend.t2v_copy_scene_prompt(int(body.get('index', -1))))
                elif p == '/api/t2v/scene/pick_clip':
                    idx = int(body.get('index', -1))
                    picked = backend.pick_dialog(
                        'open', title=f'Chọn clip cho Cảnh {idx + 1}',
                        filetypes=[('Video', '*.mp4 *.mov *.mkv *.webm'), ('Tất cả', '*.*')],
                    )
                    if not picked:
                        self._send_json(HTTPStatus.OK, {'cancelled': True})
                        return
                    self._send_json(HTTPStatus.OK, backend.t2v_assign_clip(idx, picked[0]))
                elif p == '/api/t2v/import_clips':
                    picked = backend.pick_dialog(
                        'open_multi', title='Chọn các clip tải từ muse.ai / Flow',
                        filetypes=[('Video', '*.mp4 *.mov *.mkv *.webm'), ('Tất cả', '*.*')],
                    )
                    if not picked:
                        self._send_json(HTTPStatus.OK, {'cancelled': True})
                        return
                    self._send_json(HTTPStatus.OK, backend.t2v_import_clips_batch(picked))
                elif p == '/api/t2v/clear':
                    self._send_json(HTTPStatus.OK, backend.t2v_clear_scenes())
                elif p == '/api/t2v/import_txt':
                    picked = backend.pick_dialog('open', title='Nạp kịch bản .txt', filetypes=[('Văn bản', '*.txt'), ('Tất cả', '*.*')])
                    if not picked:
                        self._send_json(HTTPStatus.OK, {'cancelled': True})
                        return
                    self._send_json(HTTPStatus.OK, backend.t2v_import_txt(picked[0]))
                elif p == '/api/t2v/export_txt':
                    clean = bool(body.get('clean', False))
                    picked = backend.pick_dialog(
                        'save', title='Xuất Prompt (.txt)',
                        default_name='muse_prompts_sach.txt' if clean else 'storyboard_prompts.txt',
                        filetypes=[('Văn bản', '*.txt')],
                    )
                    if not picked:
                        self._send_json(HTTPStatus.OK, {'cancelled': True})
                        return
                    self._send_json(HTTPStatus.OK, backend.t2v_export_txt(picked[0], clean_only=clean))
                elif p == '/api/t2v/sample_txt':
                    picked = backend.pick_dialog('save', title='Lưu tệp mẫu kịch bản (.txt)', default_name='mau_kich_ban_dora.txt', filetypes=[('Văn bản', '*.txt')])
                    if not picked:
                        self._send_json(HTTPStatus.OK, {'cancelled': True})
                        return
                    Path(picked[0]).write_text(SAMPLE_PROMPT_TEMPLATE, encoding='utf-8')
                    self._send_json(HTTPStatus.OK, {'path': picked[0]})
                elif p == '/api/t2v/project/save':
                    picked = backend.pick_dialog('save', title='Lưu dự án Storyboard', default_name='du_an_dora.json', filetypes=[('DoRa Project', '*.json')])
                    if not picked:
                        self._send_json(HTTPStatus.OK, {'cancelled': True})
                        return
                    self._send_json(HTTPStatus.OK, backend.t2v_save_project_file(picked[0]))
                elif p == '/api/t2v/project/load':
                    picked = backend.pick_dialog('open', title='Mở dự án Storyboard', filetypes=[('DoRa Project', '*.json'), ('Tất cả', '*.*')])
                    if not picked:
                        self._send_json(HTTPStatus.OK, {'cancelled': True})
                        return
                    self._send_json(HTTPStatus.OK, backend.t2v_load_project_file(picked[0]))
                elif p == '/api/t2v/generate':
                    idxs = body.get('indices')
                    auto_m = body.get('auto_merge')
                    self._send_json(HTTPStatus.OK, backend.t2v_start_generate(idxs, auto_merge=auto_m))
                elif p == '/api/t2v/merge':
                    self._send_json(HTTPStatus.OK, backend.t2v_start_merge())
                elif p == '/api/t2v/stop':
                    self._send_json(HTTPStatus.OK, backend.t2v_cancel())
                elif p == '/api/pick_path':
                    target = str(body.get('target', 'output'))
                    if target == 'cookies':
                        picked = backend.pick_dialog('open', title='Chọn tệp cookies.txt', filetypes=[('Cookies', '*.txt'), ('Tất cả', '*.*')])
                        if picked:
                            backend.update_settings({'cookies': picked[0]})
                    elif target == 't2v_output':
                        picked = backend.pick_dialog('dir', title='Chọn thư mục xuất Text → Video AI')
                        if picked:
                            backend.update_t2v_settings({'output': picked[0]})
                    else:
                        picked = backend.pick_dialog('dir', title='Chọn thư mục xuất video')
                        if picked:
                            backend.update_settings({'output': picked[0]})
                    self._send_json(HTTPStatus.OK, {'path': picked[0] if picked else ''})
                elif p == '/api/open_folder':
                    self._send_json(HTTPStatus.OK, backend.open_folder(
                        kind=str(body.get('kind', 'dub')),
                        explicit_path=str(body.get('path', '')),
                    ))
                elif p == '/api/open_file':
                    self._send_json(HTTPStatus.OK, backend.open_external_file(str(body.get('path', ''))))
                elif p == '/api/open_url':
                    self._send_json(HTTPStatus.OK, backend.open_web_url(str(body.get('url', ''))))
                elif p == '/api/update/check':
                    self._send_json(HTTPStatus.OK, backend.check_updates_now(manual=True))
                elif p == '/api/update/apply':
                    self._send_json(HTTPStatus.OK, backend.start_update_apply())
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {'error': 'Not found'})
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {'error': str(exc)})

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, f'http://127.0.0.1:{port}/'


def run_webui() -> None:
    """Launch DoRa Studio VIP PRO inside a native Windows Edge WebView2 desktop window."""
    import webview
    from webui_html import render_vip_pro_html

    backend = DoRaBackend(check_updates_on_start=True)
    server, url = start_local_server(backend, render_vip_pro_html)

    window = webview.create_window(
        title=f'DoRa Studio {APP_VERSION} — VIP PRO AI Video Suite',
        url=url,
        width=1260,
        height=820,
        min_size=(960, 680),
        background_color='#070B14',
        text_select=True,
    )
    backend._window = window

    def _on_shown():
        _apply_windows_dark_titlebar_for_pid('DoRa Studio')

    closed_once = threading.Event()

    def _on_closed():
        if closed_once.is_set():
            return
        closed_once.set()
        try:
            backend.shutdown()
        except Exception:
            pass
        try:
            server.shutdown()
            server.server_close()
        except Exception:
            pass

    window.events.shown += _on_shown
    window.events.closed += _on_closed

    storage_dir = DATA / 'webview2'
    storage_dir.mkdir(parents=True, exist_ok=True)
    start_kwargs: dict[str, Any] = {'debug': False, 'private_mode': False, 'storage_path': str(storage_dir)}
    if sys.platform == 'win32':
        start_kwargs['gui'] = 'edgechromium'
    try:
        webview.start(**start_kwargs)
    finally:
        _on_closed()
