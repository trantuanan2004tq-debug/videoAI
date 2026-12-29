from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import uuid
import wave
from dataclasses import dataclass
from http.client import HTTPException
from pathlib import Path
from threading import Event
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv('LOCALAPPDATA', str(Path.home() / '.local' / 'share'))) / 'DoRaStudio'

VOICE_REPOSITORY = 'rhasspy/piper-voices'
VOICE_REVISION = 'e929968c3761f1c281875787685a745863db838d'
DEFAULT_VOICE = 'vi_VN-vais1000-medium'
PREVIEW_TEXT = 'Xin chào! Đây là giọng đọc tiếng Việt của DoRa Studio.'
VOICE_SPEEDS = (0.85, 0.95, 1.0, 1.1, 1.2)
DEFAULT_VOICE_SPEED = 1.0
VOICE_PITCHES = (-10, -5, 0, 5, 10, 15)
DEFAULT_VOICE_PITCH = 0

TTS_PROVIDERS = ('piper', 'edge', 'vieneu', 'fpt', 'viettel')
TTS_PROVIDER_LABELS = {
    'piper': 'Piper',
    'edge': 'Edge',
    'vieneu': 'Clone giọng',
    'fpt': 'FPT.AI',
    'viettel': 'Viettel',
}
VIENEU_MODES = (
    ('v3turbo', 'Turbo 48k'),
    ('v3nano', 'Nano Nhanh'),
)
DEFAULT_VIENEU_MODE = 'v3turbo'
CUSTOM_VOICE_PREFIX = 'clone:'
VIENEU_PRESET_PREFIX = 'preset:'
VIENEU_PRESET_VOICES = (
    ('preset:Hải Đăng', 'Hải Đăng · Nam Bắc (48kHz)'),
    ('preset:Mai Anh', 'Mai Anh · Nữ Bắc (Tin tức)'),
    ('preset:Trúc Ly', 'Trúc Ly · Nữ Bắc (Tự nhiên)'),
    ('preset:Thùy Dung', 'Thùy Dung · Nữ Nam (48kHz)'),
    ('preset:Quang Sơn', 'Quang Sơn · Nam Trung (48kHz)'),
    ('preset:Ngọc Trân', 'Ngọc Trân · Nữ Trung (48kHz)'),
    ('preset:Anh Khôi', 'Anh Khôi · Nam Bắc (Kể chuyện)'),
    ('preset:Ngọc Huyền', 'Ngọc Huyền · Nữ Bắc (48kHz)'),
    ('preset:Adam bựa', 'Adam bựa · Nam Bắc (Hoạt hình)'),
    ('preset:Mỹ Duyên', 'Mỹ Duyên · Nữ (Đọc truyện)'),
    ('preset:Đức Trí', 'Đức Trí · Nam (Đọc truyện)'),
)
VIENEU_NANO_FALLBACK_MAP = {
    'Hải Đăng': 'Minh Quân',
    'Thùy Dung': 'Ái Hân',
    'Quang Sơn': 'Hữu Quân',
    'Ngọc Trân': 'Xuân Tiên',
    'Ngọc Huyền': 'Trúc Ly',
    'Adam bựa': 'Adam',
}
AUDIO_IMPORT_EXTS = (
    '.wav', '.mp3', '.m4a', '.aac', '.ogg', '.flac', '.opus', '.wma',
    '.mp4', '.mkv', '.mov', '.webm',
)
EDGE_VOICES = (
    ('vi-VN-HoaiMyNeural', 'Hoài My · Nữ Việt'),
    ('vi-VN-NamMinhNeural', 'Nam Minh · Nam Việt'),
    ('en-US-EmmaMultilingualNeural', 'Emma · Nữ (Đa ngữ)'),
    ('en-US-AvaMultilingualNeural', 'Ava · Nữ (Biểu cảm)'),
    ('en-US-AndrewMultilingualNeural', 'Andrew · Nam (Đa ngữ)'),
    ('en-US-BrianMultilingualNeural', 'Brian · Nam (Tự nhiên)'),
)
EDGE_FEMALE_VOICES = (
    'vi-VN-HoaiMyNeural',
    'en-US-EmmaMultilingualNeural',
    'en-US-AvaMultilingualNeural',
)
EDGE_MALE_VOICES = (
    'vi-VN-NamMinhNeural',
    'en-US-AndrewMultilingualNeural',
    'en-US-BrianMultilingualNeural',
)
FPT_VOICES = (
    ('banmai', 'Ban Mai · Nữ miền Bắc'),
    ('leminh', 'Lê Minh · Nam miền Bắc'),
    ('thuminh', 'Thu Minh · Nữ miền Bắc'),
    ('myan', 'Mỹ An · Nữ miền Trung'),
    ('giahuy', 'Gia Huy · Nam miền Trung'),
    ('lannhi', 'Lan Nhi · Nữ miền Nam'),
    ('linhsan', 'Linh San · Nữ miền Nam'),
)
VIETTEL_VOICES = (
    ('hn-quynhanh', 'Quỳnh Anh · Nữ miền Bắc'),
    ('hcm-diemmy', 'Diễm My · Nữ miền Nam'),
    ('hue-maingoc', 'Mai Ngọc · Nữ miền Trung'),
    ('hn-thanhtung', 'Thanh Tùng · Nam miền Bắc'),
    ('hcm-minhquan', 'Minh Quân · Nam miền Nam'),
    ('hue-baoquoc', 'Bảo Quốc · Nam miền Trung'),
    ('hn-phuongtrang', 'Phương Trang · Nữ miền Bắc'),
    ('hn-thaochi', 'Thảo Chi · Nữ miền Bắc'),
    ('hn-thanhha', 'Thanh Hà · Nữ miền Bắc'),
    ('hn-thanhphuong', 'Thanh Phương · Nữ miền Bắc'),
    ('hn-namkhanh', 'Nam Khánh · Nam miền Bắc'),
    ('hn-tienquan', 'Tiến Quân · Nam miền Bắc'),
    ('hcm-phuongly', 'Phương Ly · Nữ miền Nam'),
    ('hcm-thuydung', 'Thùy Dung · Nữ miền Nam'),
    ('hcm-thuyduyen', 'Thùy Duyên · Nữ miền Nam'),
    ('hn-leyen', 'Lệ Yên · Nữ miền Nam'),
)
TTS_VOICES_BY_PROVIDER = {
    'edge': EDGE_VOICES,
    'vieneu': VIENEU_PRESET_VOICES,
    'fpt': FPT_VOICES,
    'viettel': VIETTEL_VOICES,
}
TTS_PROVIDER_DEFAULTS = {
    'edge': {'voice': EDGE_VOICES[0][0], 'api_key': ''},
    'vieneu': {'voice': VIENEU_PRESET_VOICES[0][0], 'api_key': ''},
    'fpt': {'voice': FPT_VOICES[0][0], 'api_key': ''},
    'viettel': {'voice': VIETTEL_VOICES[0][0], 'api_key': ''},
}


def normalize_vieneu_mode(mode: str | None) -> str:
    cleaned = str(mode or '').strip().lower()
    return 'v3nano' if cleaned == 'v3nano' else DEFAULT_VIENEU_MODE


def custom_voices_dir() -> Path:
    return DATA / 'custom_voices'


def _custom_voices_index() -> Path:
    return custom_voices_dir() / 'profiles.json'


def list_custom_voices() -> list[dict]:
    """Return enrolled custom voice cloning profiles whose cleaned WAV files exist on disk."""
    index = _custom_voices_index()
    if not index.is_file():
        return []
    try:
        raw = json.loads(index.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return []
    items = raw.get('profiles') if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        return []
    base = custom_voices_dir()
    out: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        pid = str(item.get('id') or '').strip()
        name = str(item.get('name') or '').strip()
        fname = str(item.get('file') or '').strip()
        if not pid or not name or not fname:
            continue
        wav_path = base / Path(fname).name
        try:
            if not wav_path.is_file() or wav_path.stat().st_size == 0:
                continue
        except OSError:
            continue
        try:
            dur = max(0.0, float(item.get('duration') or 0.0))
        except (TypeError, ValueError):
            dur = 0.0
        out.append({
            'id': pid,
            'name': name,
            'file': wav_path.name,
            'wav_path': str(wav_path),
            'duration': round(dur, 2),
            'denoise': bool(item.get('denoise', True)),
        })
    return out


def _save_custom_voices(profiles: list[dict]) -> None:
    folder = custom_voices_dir()
    folder.mkdir(parents=True, exist_ok=True)
    serializable = [
        {
            'id': p['id'],
            'name': p['name'],
            'file': Path(p['file']).name,
            'duration': round(float(p.get('duration') or 0.0), 2),
            'denoise': bool(p.get('denoise', True)),
        }
        for p in profiles
    ]
    index = _custom_voices_index()
    staged = index.with_suffix('.tmp')
    staged.write_text(json.dumps({'version': 1, 'profiles': serializable}, ensure_ascii=False, indent=2), encoding='utf-8')
    staged.replace(index)


def get_vieneu_voice_choices() -> list[tuple[str, str]]:
    """Return all selectable VieNeu voices: enrolled cloned voices first, then built-in presets."""
    cloned = [
        (f'{CUSTOM_VOICE_PREFIX}{p["id"]}', f'🎙 {p["name"]} ({p["duration"]:.1f}s)')
        for p in list_custom_voices()
    ]
    return cloned + list(VIENEU_PRESET_VOICES)


def resolve_custom_voice(voice_id: str) -> dict:
    """Resolve a 'clone:<id>' voice identifier into its profile dict with verified WAV path."""
    cleaned = str(voice_id or '').strip()
    if not cleaned.startswith(CUSTOM_VOICE_PREFIX):
        raise ValueError(f'Mã giọng mẫu không hợp lệ: {cleaned}')
    pid = cleaned[len(CUSTOM_VOICE_PREFIX):].strip()
    for p in list_custom_voices():
        if p['id'] == pid:
            return p
    raise RuntimeError('Không tìm thấy tệp thu âm của giọng mẫu đã chọn (có thể đã bị xóa). Hãy nạp lại giọng mẫu.')


def enroll_custom_voice(
    name: str,
    source_path: Path | str,
    *,
    max_seconds: float = 12.0,
    denoise: bool = True,
) -> dict:
    """Convert any audio/video recording into a clean 44.1 kHz mono WAV profile for offline VieNeu cloning."""
    clean_name = re.sub(r'\s+', ' ', str(name or '')).strip()[:60]
    if not clean_name:
        raise ValueError('Hãy nhập tên cho hồ sơ giọng nói (ví dụ: Giọng của tôi).')
    src = Path(source_path)
    if not src.is_file() or src.stat().st_size == 0:
        raise ValueError(f'Tệp thu âm không tồn tại hoặc bị rỗng: {src.name}')

    folder = custom_voices_dir()
    folder.mkdir(parents=True, exist_ok=True)
    slug = re.sub(r'[^a-z0-9]+', '_', clean_name.lower()).strip('_')[:24] or 'voice'
    pid = f'{slug}_{uuid.uuid4().hex[:8]}'
    dest = folder / f'{pid}.wav'
    ffmpeg = tool('ffmpeg')
    no_win = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    cap_sec = max(3.0, min(30.0, float(max_seconds)))

    def _run_ff(af_expr: str) -> None:
        cmd = [
            ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
            '-i', str(src), '-vn', '-af', af_expr,
            '-t', f'{cap_sec:.2f}', '-ac', '1', '-ar', '44100', '-c:a', 'pcm_s16le', str(dest),
        ]
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=60, creationflags=no_win)
        if res.returncode != 0:
            detail = (res.stderr or res.stdout or '').strip()[-300:]
            raise RuntimeError(f'FFmpeg không đọc được tệp thu âm "{src.name}": {detail or "lỗi định dạng"}')

    try:
        # First trim leading silence gently; fall back to raw highpass if recording is quiet.
        _run_ff('highpass=f=70,silenceremove=start_periods=1:start_duration=0.1:start_threshold=-42dB')
        dur = _wav_duration(dest) or 0.0
        if dur < 1.5:
            _run_ff('highpass=f=70')
            dur = _wav_duration(dest) or 0.0
        if dur < 1.5:
            dest.unlink(missing_ok=True)
            raise ValueError(
                f'Đoạn thu âm quá ngắn ({dur:.1f} giây). '
                'Hãy chọn hoặc thu đoạn giọng nói rõ dài từ 3 đến 10 giây.'
            )
    except Exception:
        dest.unlink(missing_ok=True)
        raise

    profiles = list_custom_voices()
    profile = {
        'id': pid,
        'name': clean_name,
        'file': dest.name,
        'wav_path': str(dest),
        'duration': round(dur, 2),
        'denoise': bool(denoise),
    }
    profiles.insert(0, profile)
    _save_custom_voices(profiles)
    return profile


def delete_custom_voice(profile_id: str) -> bool:
    """Delete an enrolled custom voice profile and its stored WAV file."""
    cleaned = str(profile_id or '').strip()
    if cleaned.startswith(CUSTOM_VOICE_PREFIX):
        cleaned = cleaned[len(CUSTOM_VOICE_PREFIX):].strip()
    profiles = list_custom_voices()
    kept = []
    removed = None
    for p in profiles:
        if p['id'] == cleaned:
            removed = p
        else:
            kept.append(p)
    if removed is None:
        return False
    _save_custom_voices(kept)
    try:
        Path(removed['wav_path']).unlink(missing_ok=True)
    except OSError:
        pass
    return True


class WindowsMicRecorder:
    """Zero-dependency Windows microphone recorder using built-in winmm.dll MCI waveaudio."""

    def __init__(self, alias: str = 'dora_mic_rec'):
        self.alias = alias
        self._active = False

    def _mci(self, command: str) -> None:
        if sys.platform != 'win32':
            raise RuntimeError('Thu âm trực tiếp từ micro chỉ hỗ trợ trên Windows. Hãy bấm "📂 Nạp thu âm" để chọn file.')
        import ctypes
        winmm = ctypes.windll.winmm
        err = winmm.mciSendStringW(command, None, 0, None)
        if err:
            buf = ctypes.create_unicode_buffer(256)
            winmm.mciGetErrorStringW(err, buf, len(buf))
            detail = buf.value.strip() or f'MCI error {err}'
            raise RuntimeError(f'Không mở được micro Windows ({detail}). Kiểm tra micro hoặc quyền truy cập Micro trong Windows Settings.')

    def start(self) -> None:
        self.abort()
        self._mci(f'open new Type waveaudio Alias {self.alias}')
        try:
            self._mci(
                f'set {self.alias} time format ms bitspersample 16 channels 1 '
                'samplespersec 44100 bytespersec 88200 alignment 2'
            )
            self._mci(f'record {self.alias}')
            self._active = True
        except Exception:
            self.abort()
            raise

    def stop_and_save(self, dest_wav: Path) -> Path:
        if not self._active:
            raise RuntimeError('Chưa bắt đầu thu âm.')
        dest = Path(dest_wav).resolve()
        dest.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._mci(f'stop {self.alias}')
            self._mci(f'save {self.alias} "{dest}"')
        finally:
            self.abort()
        if not dest.is_file() or dest.stat().st_size < 1000:
            raise RuntimeError('Không ghi được âm thanh từ micro. Hãy kiểm tra lại micro và thử nói gần hơn.')
        return dest

    def abort(self) -> None:
        self._active = False
        if sys.platform != 'win32':
            return
        try:
            import ctypes
            ctypes.windll.winmm.mciSendStringW(f'close {self.alias}', None, 0, None)
        except Exception:
            pass


def _write_float_pcm_wav(samples, sample_rate: int, path: Path) -> int:
    """Write float32 [-1, 1] mono audio array to 16-bit PCM WAV and return frame count."""
    try:
        import numpy as np
    except ImportError:
        from array import array
        vals = list(samples)
        if not vals:
            return _write_empty_wav(path, int(sample_rate or RATE))
        pcm = array('h', (int(max(-1.0, min(1.0, float(v))) * 32767.0) for v in vals))
        if sys.byteorder != 'little':
            pcm.byteswap()
        raw_bytes, count = pcm.tobytes(), len(vals)
    else:
        arr = np.asarray(samples, dtype=np.float32).reshape(-1)
        if arr.size == 0:
            return _write_empty_wav(path, int(sample_rate or RATE))
        pcm_np = (np.clip(arr, -1.0, 1.0) * 32767.0).astype('<i2')
        raw_bytes, count = pcm_np.tobytes(), int(arr.size)
    path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(path), 'wb') as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(sample_rate))
        wf.writeframes(raw_bytes)
    return count


def load_vieneu_voice(
    voice_id: str,
    mode: str = DEFAULT_VIENEU_MODE,
    stage: Callable[[str], None] | None = None,
) -> dict:
    """Load offline VieNeu-TTS ONNX CPU engine and enroll cloned reference ONCE per session."""
    model_environment()
    try:
        from vieneu import Vieneu
    except ImportError as exc:
        raise RuntimeError(
            'Chưa cài đặt thư viện VieNeu-TTS trong môi trường hiện tại. '
            'Hãy cài bản DoRa Studio v2.4.0 trở lên (hoặc chạy: pip install --no-deps vieneu).'
        ) from exc

    norm_mode = normalize_vieneu_mode(mode)
    mode_label = 'v3 Nano' if norm_mode == 'v3nano' else 'v3 Turbo 48kHz'
    if stage:
        stage(f'VieNeu ({mode_label}) · Tải & nạp mô hình offline (lần đầu ~400–600 MB)…')

    threads = _whisper_cpu_threads()
    if norm_mode == 'v3nano':
        tts = Vieneu(mode='v3nano', threads=threads)
    else:
        # Always use torch-free ONNX fp32 on CPU to avoid int8 VNNI distortion on older CPUs.
        tts = Vieneu(mode='v3turbo', backend='onnx', precision='fp32', threads=threads)

    cleaned = str(voice_id or '').strip()
    if cleaned.startswith(CUSTOM_VOICE_PREFIX):
        try:
            profile = resolve_custom_voice(cleaned)
            if stage:
                stage(f'VieNeu · Phân tích & nhân bản giọng "{profile["name"]}"…')
            spk, ref_codes = tts.encode_reference(
                str(profile['wav_path']),
                denoise=bool(profile.get('denoise', True)),
            )
        except Exception:
            try:
                tts.close()
            except Exception:
                pass
            raise
        return {
            'tts': tts,
            'mode': norm_mode,
            'voice': {'speaker_emb': spk, 'codes': ref_codes, 'style': ref_codes},
            'label': profile['name'],
            'is_clone': True,
        }

    preset_name = cleaned[len(VIENEU_PRESET_PREFIX):].strip() if cleaned.startswith(VIENEU_PRESET_PREFIX) else cleaned
    if norm_mode == 'v3nano':
        preset_name = VIENEU_NANO_FALLBACK_MAP.get(preset_name, preset_name)
    avail = [vid for _, vid in (tts.list_preset_voices() or [])]
    if preset_name not in avail:
        if avail:
            preset_name = avail[0]
        else:
            preset_name = 'Minh Quân' if norm_mode == 'v3nano' else 'Hải Đăng'
    if stage:
        stage(f'VieNeu ({mode_label}) · Sẵn sàng giọng {preset_name}')
    return {
        'tts': tts,
        'mode': norm_mode,
        'voice': preset_name,
        'label': preset_name,
        'is_clone': False,
    }


def close_vieneu_voice(handle: dict | None) -> None:
    if isinstance(handle, dict):
        tts = handle.get('tts')
        if tts is not None and hasattr(tts, 'close'):
            try:
                tts.close()
            except Exception:
                pass


def synthesize_vieneu_voice(
    handle: dict,
    text: str,
    path: Path,
    *,
    speed: float = DEFAULT_VOICE_SPEED,
) -> int:
    """Synthesize Vietnamese speech with a loaded VieNeu-TTS handle to 16-bit mono WAV."""
    cleaned = _sanitize_online_tts_text(text)
    if not _has_spoken_text(cleaned):
        return _write_empty_wav(path, RATE)

    tts = handle['tts']
    mode = handle.get('mode', DEFAULT_VIENEU_MODE)
    voice_arg = handle['voice']
    rate = normalize_voice_speed(speed)

    if mode == 'v3nano':
        wav = tts.infer(cleaned, voice=voice_arg, speed=rate, apply_watermark=False)
    else:
        wav = tts.infer(cleaned, voice=voice_arg, apply_watermark=False)

    sr = int(getattr(tts, 'sample_rate', 48000 if mode == 'v3turbo' else 24000))
    if wav is None or len(wav) == 0:
        return _write_empty_wav(path, RATE)

    # Apply requested playback speed via FFmpeg atempo for v3turbo (which ignores speed kwarg).
    if mode != 'v3nano' and abs(rate - 1.0) > 0.01:
        raw_tmp = path.with_suffix('.vieneu_raw.wav')
        try:
            _write_float_pcm_wav(wav, sr, raw_tmp)
            ffmpeg = tool('ffmpeg')
            no_win = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            res = subprocess.run(
                [
                    ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                    '-i', str(raw_tmp), '-af', atempo_filters(rate),
                    '-ar', str(RATE), '-ac', '1', '-c:a', 'pcm_s16le', str(path),
                ],
                capture_output=True, text=True, timeout=60, creationflags=no_win,
            )
            if res.returncode != 0 or not path.is_file():
                raise RuntimeError(f'FFmpeg không chỉnh được tốc độ giọng VieNeu: {(res.stderr or "")[-250:]}')
            with wave.open(str(path), 'rb') as wf:
                return wf.getnframes()
        finally:
            raw_tmp.unlink(missing_ok=True)

    return _write_float_pcm_wav(wav, sr, path)


@dataclass(frozen=True)
class Voice:
    key: str
    label: str
    speakers: int
    rate: int
    note: str
    # Checksums from voices.json at VOICE_REVISION, for detecting incomplete cache entries.
    model_md5: str
    config_md5: str

    @property
    def filename(self) -> str:
        _, name, quality = self.key.split('-')
        return f'vi/vi_VN/{name}/{quality}/{self.key}.onnx'

    def describe(self, speaker_id: int) -> str:
        return self.label if self.speakers == 1 else f'{self.label} · Người đọc {speaker_id + 1:02d}'


VOICES = (
    Voice(DEFAULT_VOICE, 'VAIS 1000', 1, 22050, '22.050 Hz · Dữ liệu CC BY 4.0',
          '8a5a85614964fd22ff77694a99048d12', 'e134ef2bd72ef0a316de9b7285c52c93'),
    Voice('vi_VN-25hours_single-low', '25 Hours', 1, 16000, '16.000 Hz · Giấy phép dữ liệu chưa rõ',
          '54ff8fb35b0084336377ddd10717e1fa', 'd626bc458e9eb1a12650709bfc89d4a2'),
    Voice('vi_VN-vivos-x_low', 'VIVOS', 65, 16000, '16.000 Hz · CC BY-NC-SA 4.0 (phi thương mại)',
          'd5880d32e340f57489dcb9d4f1f7aa04', '708356072a75e33cff652f1b5d455795'),
)


def select_voice(key: str, speaker_id: int) -> Voice:
    spec = next((v for v in VOICES if v.key == key), None)
    if spec is None:
        raise ValueError('Giọng đọc không có trong danh sách Piper tiếng Việt.')
    if type(speaker_id) is not int or not 0 <= speaker_id < spec.speakers:
        raise ValueError(f'Người đọc không hợp lệ cho {spec.label}.')
    return spec


def select_online_voice(provider: str, voice_id: str) -> tuple[str, str]:
    if provider == 'vieneu':
        choices = get_vieneu_voice_choices()
        cleaned = (voice_id or '').strip()
        if not cleaned:
            return choices[0]
        match = next((pair for pair in choices if pair[0] == cleaned), None)
        if match is not None:
            return match
        if cleaned.startswith(CUSTOM_VOICE_PREFIX):
            raise ValueError('Giọng mẫu đã chọn không còn tồn tại. Hãy nạp lại giọng mẫu hoặc chọn giọng khác.')
        raise ValueError(f'Giọng "{cleaned}" không có trong danh sách VieNeu.')
    voices = TTS_VOICES_BY_PROVIDER.get(provider)
    if not voices:
        raise ValueError(f'Bộ tạo giọng đọc trực tuyến không hợp lệ: {provider}')
    cleaned = (voice_id or '').strip()
    if not cleaned:
        return voices[0]
    match = next((pair for pair in voices if pair[0] == cleaned), None)
    if match is None:
        raise ValueError(f'Giọng "{cleaned}" không có trong danh sách {TTS_PROVIDER_LABELS.get(provider, provider)}.')
    return match


def normalize_voice_speed(speed) -> float:
    if isinstance(speed, bool):
        raise ValueError('Tốc độ giọng đọc không hợp lệ.')
    try:
        value = float(speed)
    except (TypeError, ValueError) as exc:
        raise ValueError('Tốc độ giọng đọc không hợp lệ.') from exc
    if not math.isfinite(value) or not 0.5 <= value <= 2.0:
        raise ValueError('Tốc độ giọng đọc phải từ 0.5x đến 2.0x.')
    return round(value, 2)


def normalize_voice_pitch(pitch) -> int:
    if isinstance(pitch, bool):
        raise ValueError('Cao độ giọng đọc không hợp lệ.')
    try:
        value = int(round(float(pitch)))
    except (TypeError, ValueError) as exc:
        raise ValueError('Cao độ giọng đọc không hợp lệ.') from exc
    if not -25 <= value <= 25:
        raise ValueError('Cao độ giọng đọc phải từ -25Hz đến +25Hz.')
    return value


def _voice_matches(path: Path, expected: str) -> bool:
    digest = hashlib.md5(usedforsecurity=False)
    try:
        with path.open('rb') as f:
            for block in iter(lambda: f.read(1024 * 1024), b''):
                digest.update(block)
    except OSError:
        return False
    return digest.hexdigest() == expected


def _voice_asset(name: str, checksum: str, stage) -> Path:
    from huggingface_hub import constants, hf_hub_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    try:
        cached = Path(hf_hub_download(VOICE_REPOSITORY, name, revision=VOICE_REVISION, local_files_only=True))
    except LocalEntryNotFoundError:
        cached = None
    if cached is not None and _voice_matches(cached, checksum):
        return cached
    filename = Path(name).name
    if constants.HF_HUB_OFFLINE:
        raise RuntimeError(f'Piper offline thiếu hoặc hỏng {filename}. Kết nối mạng và bấm Nghe thử để tải lại.')
    stage(f'Piper · Tải {filename}')
    try:
        path = Path(hf_hub_download(VOICE_REPOSITORY, name, revision=VOICE_REVISION, force_download=cached is not None))
    except (OSError, ValueError, RuntimeError) as exc:
        raise RuntimeError(f'Không tải được {filename}. Kiểm tra mạng và dung lượng ổ đĩa. {exc}') from exc
    if not _voice_matches(path, checksum):
        raise RuntimeError(f'Tệp {filename} không khớp danh mục Piper. Hãy tải lại giọng.')
    return path


def _piper():
    try:
        import piper_tts as piper
    except ModuleNotFoundError as exc:
        if exc.name != 'piper_tts':
            raise
        import piper
    return piper


def load_voice(key: str, speaker_id: int, stage):
    spec = select_voice(key, speaker_id)
    stage(f'Piper · Chuẩn bị {spec.describe(speaker_id)}')
    model = _voice_asset(spec.filename, spec.model_md5, stage)
    config = _voice_asset(spec.filename + '.json', spec.config_md5, stage)
    stage(f'Piper · Nạp {spec.describe(speaker_id)}')
    voice = _piper().PiperVoice.load(str(model), config_path=str(config))
    if (voice.config.num_speakers, voice.config.sample_rate) != (spec.speakers, spec.rate):
        raise RuntimeError(f'Cấu hình giọng {spec.label} không khớp mô hình.')
    return voice


def synthesize_voice(voice, speaker_id: int, text: str, path: Path, *, speed: float = DEFAULT_VOICE_SPEED):
    rate = normalize_voice_speed(speed)
    if abs(rate - 1.0) > 1e-6:
        settings = _piper().SynthesisConfig(speaker_id=speaker_id, length_scale=round(1.0 / rate, 4))
    else:
        settings = _piper().SynthesisConfig(speaker_id=speaker_id)
    with wave.open(str(path), 'wb') as output:
        # A punctuation-only segment may yield no chunks. Let the timeline keep it silent.
        output.setparams((1, 2, voice.config.sample_rate, 0, 'NONE', ''))
        voice.synthesize_wav(text, output, syn_config=settings)
        return output.getnframes()


def _has_spoken_text(text: str) -> bool:
    return bool(re.search(r'[0-9A-Za-zÀ-ỹ\u4e00-\u9fff]', text or ''))


def _write_empty_wav(path: Path, sample_rate: int = 24000) -> int:
    with wave.open(str(path), 'wb') as output:
        output.setparams((1, 2, sample_rate, 0, 'NONE', ''))
    return 0


def _decode_audio_to_wav(src: Path, dst: Path, *, sample_rate: int = 24000) -> int:
    """Ensure downloaded TTS audio (MP3/WAV) is a standard mono 16-bit PCM WAV."""
    try:
        with wave.open(str(src), 'rb') as wf:
            if (wf.getnchannels() == 1 and wf.getsampwidth() == 2
                    and wf.getframerate() == sample_rate and wf.getcomptype() == 'NONE'):
                frames = wf.getnframes()
                if src.resolve() != dst.resolve():
                    shutil.copyfile(src, dst)
                return frames
    except (wave.Error, OSError, EOFError):
        pass

    ff = tool('ffmpeg')
    cmd = [
        ff, '-y', '-hide_banner', '-loglevel', 'error',
        '-i', str(src), '-ar', str(sample_rate), '-ac', '1', '-c:a', 'pcm_s16le', str(dst),
    ]
    res = subprocess.run(
        cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
    )
    if res.returncode != 0 or not dst.is_file():
        err = res.stderr.decode('utf-8', errors='replace').strip()
        raise RuntimeError(f'FFmpeg không giải mã được âm thanh TTS: {err or f"mã {res.returncode}"}')
    with wave.open(str(dst), 'rb') as wf:
        return wf.getnframes()


_ONLINE_TTS_STRIP_RE = re.compile(
    r'[\u3000-\u303f\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff00-\uffef'
    r'\U00010000-\U0010ffff*_`#~<>|\\\x00-\x1f\x7f]+'
)
_ONLINE_TTS_STRICT_RE = re.compile(r'[^0-9A-Za-zÀ-ỹ\s.,?!-]+')


def _sanitize_online_tts_text(text: str, *, strict: bool = False) -> str:
    cleaned = _ONLINE_TTS_STRIP_RE.sub(' ', text or '')
    cleaned = re.sub(r'\[[^\]]*\]', ' ', cleaned)
    if strict:
        cleaned = _ONLINE_TTS_STRICT_RE.sub(' ', cleaned)
    cleaned = re.sub(r'\s+', ' ', cleaned).strip()
    return cleaned


def _edge_rate_str(speed: float) -> str:
    pct = int(round((normalize_voice_speed(speed) - 1.0) * 100))
    return f'{pct:+d}%'


def _edge_pitch_str(pitch_hz: int) -> str:
    hz = normalize_voice_pitch(pitch_hz)
    return f'{hz:+d}Hz'


def _edge_fallback_order(voice_id: str) -> list[str]:
    primary = select_online_voice('edge', voice_id)[0]
    if primary in EDGE_MALE_VOICES:
        pool = (*EDGE_MALE_VOICES, 'vi-VN-HoaiMyNeural')
    else:
        pool = (*EDGE_FEMALE_VOICES, 'vi-VN-NamMinhNeural')
    return [primary] + [v for v in pool if v != primary]


def _create_edge_communicate(edge_tts, text: str, voice: str, rate: str, pitch: str, *, max_retries: int = 1):
    try:
        return edge_tts.Communicate(
            text, voice=voice, rate=rate, pitch=pitch,
            max_retries=max_retries, retry_delay=1.5,
        )
    except TypeError:
        return edge_tts.Communicate(text, voice=voice, rate=rate, pitch=pitch)


def _synthesize_edge_tts(
    voice_id: str,
    text: str,
    path: Path,
    *,
    speed: float = DEFAULT_VOICE_SPEED,
    pitch: int = DEFAULT_VOICE_PITCH,
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
    allow_skip: bool = False,
    edge_state: dict | None = None,
) -> int:
    try:
        import edge_tts
    except ImportError as exc:
        raise RuntimeError(
            'Chưa có thư viện edge-tts cho giọng Microsoft Edge Neural. '
            'Hãy cập nhật bộ cài DoRa Studio (.exe) mới nhất hoặc chạy: pip install edge-tts'
        ) from exc

    active_id = edge_state['voice'] if isinstance(edge_state, dict) and edge_state.get('voice') else voice_id
    voice_code, voice_label = select_online_voice('edge', active_id)
    cleaned = _sanitize_online_tts_text(text)
    if not _has_spoken_text(cleaned):
        return _write_empty_wav(path, RATE)

    if isinstance(edge_state, dict):
        dead: set[str] = edge_state.setdefault('dead_voices', set())
        candidates = [v for v in _edge_fallback_order(voice_code) if v not in dead]
        if not candidates:
            candidates = [voice_code]
    else:
        dead = set()
        candidates = [voice_code]

    rate_s = _edge_rate_str(speed)
    pitch_s = _edge_pitch_str(pitch)
    raw_mp3 = path.with_suffix('.edge.mp3')
    last_exc: Exception | None = None
    try:
        for cand_idx, candidate in enumerate(candidates):
            cand_code, cand_label = select_online_voice('edge', candidate)
            if cand_idx > 0 and log:
                log(f'Edge Neural: tự chuyển sang giọng dự phòng "{cand_label}"…')
            # Polite retries: primary gets 2 outer tries; backup voices get 1 fast try so failover stays snappy.
            retry_delays = (2.0,) if cand_idx == 0 else ()
            tried_strict = False
            current_text = cleaned
            for attempt in range(len(retry_delays) + 1):
                if stop and stop.is_set():
                    raise Cancelled('Đã yêu cầu dừng.')
                try:
                    raw_mp3.unlink(missing_ok=True)
                    comm = _create_edge_communicate(
                        edge_tts, current_text, cand_code, rate_s, pitch_s,
                        max_retries=1 if cand_idx == 0 else 0,
                    )
                    if hasattr(comm, 'save_sync'):
                        comm.save_sync(str(raw_mp3))
                    else:
                        asyncio.run(comm.save(str(raw_mp3)))
                    if raw_mp3.is_file() and raw_mp3.stat().st_size > 0:
                        if isinstance(edge_state, dict):
                            edge_state['voice'] = cand_code
                        return _decode_audio_to_wav(raw_mp3, path, sample_rate=RATE)
                    last_exc = RuntimeError('Edge Neural không trả về dữ liệu âm thanh.')
                except Cancelled:
                    raise
                except Exception as exc:
                    last_exc = exc
                    exc_name = type(exc).__name__
                    is_conn_drop = (
                        exc_name == 'ConnectionClosedBeforeAudio'
                        or 'closed the connection' in str(exc).lower()
                    )
                    is_no_audio = exc_name == 'NoAudioReceived' or 'no audio' in str(exc).lower()
                    if is_no_audio and not is_conn_drop:
                        if not tried_strict:
                            tried_strict = True
                            strict_text = _sanitize_online_tts_text(current_text, strict=True)
                            if strict_text and strict_text != current_text and _has_spoken_text(strict_text):
                                current_text = strict_text
                                if log:
                                    log('Edge Neural: lọc bớt ký tự đặc biệt rồi thử đọc lại câu này…')
                                continue
                        if allow_skip:
                            if log:
                                log(f'Cảnh báo Edge Neural: bỏ qua 1 câu không đọc được ("{current_text[:40]}").')
                            return _write_empty_wav(path, RATE)
                        break  # Plain NoAudioReceived for this voice — move to backup voice if any.
                if attempt < len(retry_delays):
                    delay = retry_delays[attempt]
                    if log:
                        log(f'Edge Neural ({cand_code}) tạm gián đoạn/quá tải, đợi {int(delay)}s rồi thử lại…')
                    if stop and stop.wait(delay):
                        raise Cancelled('Đã yêu cầu dừng.')
                    elif not stop:
                        time.sleep(delay)
            if isinstance(edge_state, dict):
                dead.add(cand_code)

        raise RuntimeError(
            f'Edge Neural ({voice_label}) tạm bị Microsoft giới hạn hoặc quá tải ({type(last_exc).__name__}). '
            'Hãy thử chọn "Emma · Nữ (Đa ngữ)" / "Nam Minh · Nam Việt", tắt VPN/Proxy, '
            'hoặc chuyển sang "Piper (Offline)" / "FPT.AI" / "Viettel AI".'
        ) from last_exc
    finally:
        raw_mp3.unlink(missing_ok=True)


def _fpt_speed_str(speed: float) -> str:
    # FPT.AI v5 speed accepts integer -3 (slowest) to +3 (fastest), 0 = normal.
    step = max(-3, min(3, int(round((normalize_voice_speed(speed) - 1.0) * 10))))
    return str(step)


def _synthesize_fpt_tts(
    voice_id: str,
    text: str,
    path: Path,
    *,
    speed: float = DEFAULT_VOICE_SPEED,
    api_key: str = '',
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
) -> int:
    key = (api_key or '').strip()
    if not key:
        raise RuntimeError('Chưa nhập API Key FPT.AI. Lấy key miễn phí tại console.fpt.ai rồi dán vào mục Giọng đọc.')
    voice_code, _ = select_online_voice('fpt', voice_id)
    clean = text.strip()
    if len(clean) < 3:
        clean = f'{clean}...'
    headers = {
        'api_key': key,
        'voice': voice_code,
        'speed': _fpt_speed_str(speed),
        'format': 'mp3',
        'Cache-Control': 'no-cache',
        'User-Agent': 'DoRaStudio/2.1',
    }
    body = clean.encode('utf-8')
    async_url = ''
    for attempt in range(3):
        if stop and stop.is_set():
            raise Cancelled('Đã yêu cầu dừng.')
        req = Request('https://api.fpt.ai/hmi/tts/v5', data=body, headers=headers, method='POST')
        try:
            with urlopen(req, timeout=30) as resp:
                raw_json = resp.read().decode('utf-8', errors='replace')
            data = json.loads(raw_json)
        except HTTPError as exc:
            detail = _extract_http_error_detail(exc)
            if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                delay = float(2 * (attempt + 1))
                if log:
                    log(f'FPT.AI TTS tạm bận (HTTP {exc.code}), thử lại sau {int(delay)}s…')
                if stop and stop.wait(delay):
                    raise Cancelled('Đã yêu cầu dừng.')
                elif not stop:
                    time.sleep(delay)
                continue
            if exc.code in (401, 403):
                raise RuntimeError(f'FPT.AI API Key không hợp lệ hoặc đã hết hạn mức (HTTP {exc.code}). {detail}'.strip()) from exc
            raise RuntimeError(f'FPT.AI TTS lỗi HTTP {exc.code}: {detail or exc.reason}') from exc
        except (URLError, TimeoutError, OSError) as exc:
            if attempt < 2:
                delay = float(2 * (attempt + 1))
                if stop and stop.wait(delay):
                    raise Cancelled('Đã yêu cầu dừng.')
                elif not stop:
                    time.sleep(delay)
                continue
            raise RuntimeError(f'Không kết nối được FPT.AI TTS: {exc}') from exc
        except ValueError as exc:
            raise RuntimeError(f'FPT.AI TTS trả về dữ liệu không hợp lệ: {exc}') from exc

        if data.get('error', 0) != 0 or not data.get('async'):
            msg = data.get('message') or f'mã lỗi {data.get("error")}'
            raise RuntimeError(f'FPT.AI TTS từ chối yêu cầu: {msg}')
        async_url = str(data['async']).strip()
        break

    parsed_async = urlparse(async_url)
    if parsed_async.scheme not in ('https', 'http') or not parsed_async.netloc:
        raise RuntimeError('FPT.AI TTS trả về liên kết âm thanh không hợp lệ.')

    # FPT.AI renders audio asynchronously; poll the returned link until ready.
    raw_audio = path.with_suffix('.fpt.mp3')
    deadline = time.monotonic() + 40.0
    delays = (0.6, 1.0, 1.2, 1.5, 2.0)
    poll_idx = 0
    try:
        while True:
            if stop and stop.is_set():
                raise Cancelled('Đã yêu cầu dừng.')
            try:
                dl_req = Request(async_url, headers={'User-Agent': 'DoRaStudio/2.1'})
                with urlopen(dl_req, timeout=20) as resp:
                    audio_bytes = resp.read()
                if audio_bytes:
                    raw_audio.write_bytes(audio_bytes)
                    return _decode_audio_to_wav(raw_audio, path, sample_rate=RATE)
            except HTTPError as exc:
                if exc.code not in (403, 404, 429, 500, 502, 503, 504):
                    raise RuntimeError(f'Không tải được âm thanh FPT.AI (HTTP {exc.code}).') from exc
            except (URLError, TimeoutError, OSError):
                pass
            if time.monotonic() >= deadline:
                raise RuntimeError('Hết thời gian chờ FPT.AI xử lý âm thanh. Hãy thử lại sau.')
            wait_s = delays[min(poll_idx, len(delays) - 1)]
            poll_idx += 1
            if stop and stop.wait(wait_s):
                raise Cancelled('Đã yêu cầu dừng.')
            elif not stop:
                time.sleep(wait_s)
    finally:
        raw_audio.unlink(missing_ok=True)


def _synthesize_viettel_tts(
    voice_id: str,
    text: str,
    path: Path,
    *,
    speed: float = DEFAULT_VOICE_SPEED,
    api_key: str = '',
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
) -> int:
    token = (api_key or '').strip()
    if not token:
        raise RuntimeError('Chưa nhập Token Viettel AI. Lấy token tại viettelai.vn/dashboard/token rồi dán vào mục Giọng đọc.')
    voice_code, _ = select_online_voice('viettel', voice_id)
    clamped_speed = round(max(0.8, min(1.2, normalize_voice_speed(speed))), 2)
    payload = json.dumps({
        'text': text.strip(),
        'voice': voice_code,
        'speed': clamped_speed,
        'tts_return_option': 2,  # WAV
        'token': token,
        'without_filter': False,
    }, ensure_ascii=False).encode('utf-8')
    headers = {
        'Content-Type': 'application/json',
        'accept': '*/*',
        'User-Agent': 'DoRaStudio/2.1',
    }
    raw_audio = path.with_suffix('.viettel.audio')
    try:
        for attempt in range(3):
            if stop and stop.is_set():
                raise Cancelled('Đã yêu cầu dừng.')
            req = Request('https://viettelai.vn/tts/speech_synthesis', data=payload, headers=headers, method='POST')
            try:
                with urlopen(req, timeout=35) as resp:
                    ctype = (resp.headers.get('Content-Type') or '').lower()
                    audio_bytes = resp.read()
                if not audio_bytes:
                    raise RuntimeError('Viettel AI TTS trả về tệp âm thanh rỗng.')
                if 'json' in ctype or audio_bytes.lstrip().startswith(b'{'):
                    try:
                        err_obj = json.loads(audio_bytes.decode('utf-8', errors='replace'))
                        msg = err_obj.get('vi_message') or err_obj.get('en_message') or str(err_obj)
                    except ValueError:
                        msg = audio_bytes.decode('utf-8', errors='replace')[:200]
                    raise RuntimeError(f'Viettel AI TTS: {msg}')
                raw_audio.write_bytes(audio_bytes)
                return _decode_audio_to_wav(raw_audio, path, sample_rate=RATE)
            except HTTPError as exc:
                raw_err = ''
                try:
                    raw_err = exc.read().decode('utf-8', errors='replace')
                except OSError:
                    pass
                detail = ''
                if raw_err:
                    try:
                        err_obj = json.loads(raw_err)
                        detail = err_obj.get('vi_message') or err_obj.get('en_message') or ''
                    except ValueError:
                        detail = raw_err[:200]
                if exc.code in (429, 500, 502, 503, 504) and attempt < 2:
                    delay = float(2 * (attempt + 1))
                    if log:
                        log(f'Viettel AI TTS tạm bận (HTTP {exc.code}), thử lại sau {int(delay)}s…')
                    if stop and stop.wait(delay):
                        raise Cancelled('Đã yêu cầu dừng.')
                    elif not stop:
                        time.sleep(delay)
                    continue
                if exc.code in (401, 403):
                    raise RuntimeError(f'Token Viettel AI không hợp lệ hoặc chưa có quyền truy cập (HTTP {exc.code}). {detail}'.strip()) from exc
                raise RuntimeError(f'Viettel AI TTS lỗi HTTP {exc.code}: {detail or exc.reason}') from exc
            except (URLError, TimeoutError, OSError) as exc:
                if attempt < 2:
                    delay = float(2 * (attempt + 1))
                    if stop and stop.wait(delay):
                        raise Cancelled('Đã yêu cầu dừng.')
                    elif not stop:
                        time.sleep(delay)
                    continue
                raise RuntimeError(f'Không kết nối được Viettel AI TTS: {exc}') from exc
        raise RuntimeError('Không nhận được phản hồi từ Viettel AI TTS.')
    finally:
        raw_audio.unlink(missing_ok=True)


def synthesize_online_voice(
    provider: str,
    voice_id: str,
    text: str,
    path: Path,
    *,
    speed: float = DEFAULT_VOICE_SPEED,
    pitch: int = DEFAULT_VOICE_PITCH,
    api_key: str = '',
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
    allow_skip: bool = False,
    edge_state: dict | None = None,
) -> int:
    cleaned = _sanitize_online_tts_text(text)
    if not _has_spoken_text(cleaned):
        return _write_empty_wav(path, RATE)
    if provider == 'edge':
        return _synthesize_edge_tts(
            voice_id, cleaned, path, speed=speed, pitch=pitch,
            stop=stop, log=log, allow_skip=allow_skip, edge_state=edge_state,
        )
    if provider == 'fpt':
        return _synthesize_fpt_tts(voice_id, cleaned, path, speed=speed, api_key=api_key, stop=stop, log=log)
    if provider == 'viettel':
        return _synthesize_viettel_tts(voice_id, cleaned, path, speed=speed, api_key=api_key, stop=stop, log=log)
    raise ValueError(f'Bộ tạo giọng đọc không hợp lệ: {provider}')


def preview_voice(
    key: str,
    speaker_id: int,
    folder: Path,
    stage,
    *,
    speed: float = DEFAULT_VOICE_SPEED,
    tts_provider: str = 'piper',
    tts_voice: str = '',
    tts_pitch: int = DEFAULT_VOICE_PITCH,
    tts_api_key: str = '',
    vieneu_mode: str = DEFAULT_VIENEU_MODE,
    stop: Event | None = None,
):
    rate = normalize_voice_speed(speed)
    sample = folder / 'preview.wav'
    if tts_provider == 'piper':
        voice = load_voice(key, speaker_id, stage)
        stage('Piper · Tạo câu nghe thử')
        if not synthesize_voice(voice, speaker_id, PREVIEW_TEXT, sample, speed=rate):
            raise RuntimeError('Piper không tạo được âm thanh nghe thử.')
        stage('Piper · Đang phát mẫu')
    elif tts_provider == 'vieneu':
        voice_code, voice_label = select_online_voice('vieneu', tts_voice)
        handle = load_vieneu_voice(voice_code, mode=vieneu_mode, stage=stage)
        try:
            stage(f'VieNeu · Tạo câu nghe thử ({voice_label})')
            if not synthesize_vieneu_voice(handle, PREVIEW_TEXT, sample, speed=rate):
                raise RuntimeError('VieNeu-TTS không tạo được âm thanh nghe thử.')
        finally:
            close_vieneu_voice(handle)
        stage('VieNeu · Đang phát mẫu')
    else:
        label = TTS_PROVIDER_LABELS.get(tts_provider, tts_provider)
        _, voice_label = select_online_voice(tts_provider, tts_voice)
        stage(f'{label} · Tạo câu nghe thử ({voice_label})')
        if not synthesize_online_voice(
            tts_provider, tts_voice, PREVIEW_TEXT, sample,
            speed=rate, pitch=tts_pitch, api_key=tts_api_key, stop=stop,
        ):
            raise RuntimeError(f'{label} không tạo được âm thanh nghe thử.')
        stage(f'{label} · Đang phát mẫu')
    try:
        import winsound
        winsound.PlaySound(str(sample), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
    except (ImportError, RuntimeError, OSError) as exc:
        raise RuntimeError('Không phát được mẫu. Kiểm tra thiết bị âm thanh Windows.') from exc


TRANSLATOR_PROVIDERS = ('gemini', 'openai', 'ollama', 'marian')
TRANSLATOR_LABELS = {
    'gemini': 'Gemini (Free)',
    'openai': 'Groq / OpenAI',
    'ollama': 'Ollama Local',
    'marian': 'MarianMT (Cũ)',
}
TRANSLATION_STYLES = {
    'movie': (
        'Phim / Hoạt hình',
        'Phong cách lồng tiếng phim/hoạt hình: lời thoại giàu cảm xúc, tự nhiên như diễn viên lồng tiếng Việt, '
        'xưng hô nhất quán đúng vai vế nhân vật (anh/em, cậu/tớ, tôi/ông, cháu/chú, con/bố mẹ...), '
        'giữ chuẩn và nhất quán tên riêng xuyên suốt video.',
    ),
    'ancient': (
        'Cổ trang / Tu tiên',
        'Phong cách phim/hoạt hình cổ trang, tu tiên, kiếm hiệp, huyền huyễn: lời thoại hào sảng, cổ phong mà dễ nghe; '
        'xưng hô chuẩn vai vế cổ trang (ta/ngươi, huynh/đệ, sư huynh/sư muội, sư tôn/đồ nhi, tiền bối/vãn bối, bản tọa, tại hạ); '
        'dùng đúng thuật ngữ Hán-Việt quen thuộc với khán giả Việt (linh khí, công pháp, cảnh giới, tông môn...).',
    ),
    'tiktok': (
        'Review / TikTok',
        'Phong cách review phim / TikTok: ngắn gọn, cuốn hút, bắt tai, nhịp kể chuyện nhanh và tự nhiên '
        'như người Việt thuyết minh, tránh câu văn dịch máy dài dòng.',
    ),
    'casual': (
        'Đời thường',
        'Phong cách giao tiếp đời thường Việt Nam: gần gũi, dễ hiểu, tự nhiên như nói chuyện hằng ngày, '
        'không dùng từ Hán-Việt cứng nhắc khi không cần thiết.',
    ),
}
PROVIDER_DEFAULTS = {
    'gemini': {
        'model': 'gemini-3.5-flash-lite',
        'base_url': '',
        'api_key': '',
    },
    'openai': {
        'model': 'qwen/qwen3.8-27b',
        'base_url': 'https://api.groq.com/openai/v1',
        'api_key': '',
    },
    'ollama': {
        'model': 'qwen2.5:7b',
        'base_url': 'http://localhost:11434',
        'api_key': '',
    },
    'marian': {
        'model': 'Helsinki-NLP/opus-mt-zh-vi',
        'base_url': '',
        'api_key': '',
    },
}
GEMINI_FREE_FALLBACKS = (
    'gemini-3.5-flash-lite',
    'gemini-3.1-flash-lite',
    'gemini-3.8-flash',
    'gemini-3.6-flash',
    'gemini-helium',
    'gemini-4-hydrogen',
    'gemini-2.5-flash-lite',
)
GROQ_FREE_FALLBACKS = (
    'qwen/qwen3.8-27b',
    'openai/gpt-oss-120b',
    'openai/gpt-oss-20b',
    'llama-3.3-70b-versatile',
    'llama-3.1-8b-instant',
)
LLM_BATCH_SIZE = 120
LLM_LOOKBEHIND = 8
LLM_LOOKAHEAD = 4
LLM_MAX_VISION_FRAMES = 32
WHISPER_ZH_PROMPT = '以下是普通话简体中文对话字幕，请准确识别人名、称呼与标点符号。'


MUSIC_MODES = ('demucs', 'fast', 'off')
MUSIC_MODE_LABELS = {
    'demucs': 'Demucs (Đẹp)',
    'fast': 'Siêu tốc 2s',
    'off': 'Tắt',
}


def default_settings() -> dict:
    return {
        'output': str(Path.home() / 'DoRaStudio'),
        'whisper': 'small',
        'voice': DEFAULT_VOICE,
        'speaker_id': 0,
        'voice_speed': DEFAULT_VOICE_SPEED,
        'tts_provider': 'piper',
        'tts_pitch': DEFAULT_VOICE_PITCH,
        'vieneu_mode': DEFAULT_VIENEU_MODE,
        'tts_providers': {k: dict(v) for k, v in TTS_PROVIDER_DEFAULTS.items()},
        'keep': True,
        'music_mode': 'demucs',
        'burn': True,
        'export_clean': False,
        'keep_resolution': True,
        'hw_encode': True,
        'music': 35.0,
        'mask': 0,
        'cookies': '',
        'translator': 'gemini',
        'translator_style': 'movie',
        'translator_context': '',
        'translator_series': '',
        'translator_vision': True,
        'translator_proofread': True,
        'review_subtitles': False,
        'providers': {k: dict(v) for k, v in PROVIDER_DEFAULTS.items()},
    }


def load_settings() -> dict:
    """Load locally persisted user preferences and API keys from DATA/settings.json."""
    cfg = default_settings()
    path = DATA / 'settings.json'
    if not path.is_file():
        return cfg
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(raw, dict):
            return cfg
    except (OSError, ValueError):
        return cfg
    for key in ('output', 'whisper', 'cookies', 'translator', 'translator_style', 'translator_context', 'translator_series'):
        if isinstance(raw.get(key), str):
            cfg[key] = raw[key]
    try:
        spec = select_voice(raw.get('voice'), raw.get('speaker_id', 0))
    except ValueError:
        pass  # Missing, retired or invalid voice settings use the original VAIS voice.
    else:
        cfg.update(voice=spec.key, speaker_id=raw.get('speaker_id', 0))
    try:
        if 'voice_speed' in raw:
            cfg['voice_speed'] = normalize_voice_speed(raw.get('voice_speed'))
    except ValueError:
        pass
    raw_tts_prov = raw.get('tts_provider')
    if isinstance(raw_tts_prov, str) and raw_tts_prov in TTS_PROVIDERS:
        cfg['tts_provider'] = raw_tts_prov
    try:
        if 'tts_pitch' in raw:
            cfg['tts_pitch'] = normalize_voice_pitch(raw.get('tts_pitch'))
    except ValueError:
        pass
    if isinstance(raw.get('vieneu_mode'), str):
        cfg['vieneu_mode'] = normalize_vieneu_mode(raw.get('vieneu_mode'))
    saved_tts_providers = raw.get('tts_providers')
    if isinstance(saved_tts_providers, dict):
        for name, defaults in TTS_PROVIDER_DEFAULTS.items():
            entry = saved_tts_providers.get(name)
            if isinstance(entry, dict):
                merged = dict(defaults)
                raw_voice = entry.get('voice')
                if isinstance(raw_voice, str):
                    try:
                        merged['voice'] = select_online_voice(name, raw_voice)[0]
                    except ValueError:
                        pass
                if isinstance(entry.get('api_key'), str):
                    merged['api_key'] = entry['api_key']
                cfg['tts_providers'][name] = merged
    for key in (
        'keep', 'burn', 'export_clean', 'keep_resolution', 'hw_encode',
        'translator_vision', 'translator_proofread', 'review_subtitles',
    ):
        if isinstance(raw.get(key), bool):
            cfg[key] = raw[key]
    raw_mode = raw.get('music_mode')
    if isinstance(raw_mode, str) and raw_mode in MUSIC_MODES:
        cfg['music_mode'] = raw_mode
        cfg['keep'] = raw_mode != 'off'
    elif not cfg['keep']:
        cfg['music_mode'] = 'off'
    if isinstance(raw.get('music'), (int, float)) and 0 <= float(raw['music']) <= 100:
        cfg['music'] = float(raw['music'])
    if isinstance(raw.get('mask'), int) and 0 <= raw['mask'] <= 40:
        cfg['mask'] = raw['mask']
    if cfg['translator'] not in TRANSLATOR_PROVIDERS:
        cfg['translator'] = 'gemini'
    if cfg['translator_style'] not in TRANSLATION_STYLES:
        cfg['translator_style'] = 'movie'
    saved_providers = raw.get('providers')
    if isinstance(saved_providers, dict):
        for name, defaults in PROVIDER_DEFAULTS.items():
            entry = saved_providers.get(name)
            if isinstance(entry, dict):
                merged = dict(defaults)
                for field in ('model', 'base_url', 'api_key'):
                    if isinstance(entry.get(field), str):
                        merged[field] = entry[field]
                cfg['providers'][name] = merged
    return cfg


def save_settings(data: dict) -> Path:
    """Atomically save user preferences and API keys locally under DATA/settings.json."""
    DATA.mkdir(parents=True, exist_ok=True)
    target = DATA / 'settings.json'
    tmp = target.with_suffix('.json.tmp')
    payload = json.dumps(data, ensure_ascii=False, indent=2)
    tmp.write_text(payload, encoding='utf-8')
    if sys.platform != 'win32':
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    os.replace(tmp, target)
    return target


def _normalize_series_key(series_name: str) -> str:
    return re.sub(r'\s+', ' ', (series_name or '').strip()).casefold()


def _load_all_series_memory() -> dict[str, dict]:
    path = DATA / 'series_memory.json'
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
        return raw if isinstance(raw, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_all_series_memory(store: dict[str, dict]) -> Path:
    DATA.mkdir(parents=True, exist_ok=True)
    target = DATA / 'series_memory.json'
    tmp = target.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(store, ensure_ascii=False, indent=2), encoding='utf-8')
    os.replace(tmp, target)
    return target


def list_series_names() -> list[str]:
    """Return saved series display names ordered by most recently updated."""
    store = _load_all_series_memory()
    entries = [v for v in store.values() if isinstance(v, dict) and isinstance(v.get('name'), str) and v['name'].strip()]
    entries.sort(key=lambda e: str(e.get('updated_at', '')), reverse=True)
    return [e['name'].strip() for e in entries]


def load_series_memory(series_name: str) -> dict:
    """Load persisted characters, pronoun rules, and glossary for a series."""
    key = _normalize_series_key(series_name)
    if not key:
        return {}
    entry = _load_all_series_memory().get(key)
    if not isinstance(entry, dict):
        return {}
    return {
        'name': str(entry.get('name') or series_name).strip(),
        'summary': str(entry.get('summary') or '').strip(),
        'characters': list(entry.get('characters') or [])[:30],
        'pronoun_rules': list(entry.get('pronoun_rules') or [])[:25],
        'glossary': dict(entry.get('glossary') or {}),
    }


def merge_series_memory(series_name: str, bible: dict, extra_glossary: dict[str, str] | None = None) -> Path | None:
    """Merge newly discovered characters, pronoun rules, and glossary terms into series memory."""
    clean_name = re.sub(r'\s+', ' ', (series_name or '').strip())
    key = _normalize_series_key(clean_name)
    if not key:
        return None
    store = _load_all_series_memory()
    existing = store.get(key) if isinstance(store.get(key), dict) else {}

    glossary: dict[str, str] = {}
    for src in (existing.get('glossary'), bible.get('glossary'), extra_glossary):
        if isinstance(src, dict):
            for k, v in src.items():
                if isinstance(k, str) and isinstance(v, str):
                    ck, cv = k.strip(), re.sub(r'\s+', ' ', v).strip()
                    if ck and cv and len(ck) <= 40 and len(cv) <= 60:
                        glossary[ck] = cv
    if len(glossary) > 120:
        glossary = dict(list(glossary.items())[-120:])

    # Merge characters keyed by normalized name so repeated episodes refine rather than duplicate.
    char_map: dict[str, dict] = {}
    for src_chars in (existing.get('characters'), bible.get('characters')):
        if not isinstance(src_chars, list):
            continue
        for item in src_chars:
            if isinstance(item, dict):
                cname = re.sub(r'\s+', ' ', str(item.get('name') or '')).strip()
                if not cname:
                    continue
                ckey = cname.casefold()
                prev = char_map.get(ckey, {'name': cname})
                for field in ('role', 'gender', 'pronouns'):
                    val = re.sub(r'\s+', ' ', str(item.get(field) or '')).strip()
                    if val:
                        prev[field] = val[:140]
                char_map[ckey] = prev
    characters = list(char_map.values())[-30:]

    rules_seen: set[str] = set()
    pronoun_rules: list[str] = []
    for src_rules in (existing.get('pronoun_rules'), bible.get('pronoun_rules')):
        if not isinstance(src_rules, list):
            continue
        for rule in src_rules:
            if isinstance(rule, str):
                cleaned = re.sub(r'\s+', ' ', rule).strip()
                if cleaned and cleaned.casefold() not in rules_seen:
                    rules_seen.add(cleaned.casefold())
                    pronoun_rules.append(cleaned[:180])
    pronoun_rules = pronoun_rules[-25:]

    summary = re.sub(r'\s+', ' ', str(bible.get('summary') or existing.get('summary') or '')).strip()[:400]
    store[key] = {
        'name': clean_name,
        'summary': summary,
        'characters': characters,
        'pronoun_rules': pronoun_rules,
        'glossary': glossary,
        'updated_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
    }
    return _save_all_series_memory(store)


def delete_series_memory(series_name: str) -> bool:
    key = _normalize_series_key(series_name)
    if not key:
        return False
    store = _load_all_series_memory()
    if key not in store:
        return False
    store.pop(key, None)
    _save_all_series_memory(store)
    return True


def python_cli():
    exe = Path(sys.executable)
    return str(exe.with_name('python.exe')) if exe.name.lower() == 'pythonw.exe' else str(exe)

def model_environment():
    DATA.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault('HF_HOME', str(DATA / 'models' / 'huggingface'))
    os.environ.setdefault('TORCH_HOME', str(DATA / 'models' / 'torch'))
    os.environ.setdefault('HF_HUB_DISABLE_TELEMETRY', '1')
    os.environ.setdefault('HF_HUB_DISABLE_SYMLINKS_WARNING', '1')
    os.environ.setdefault('HF_HUB_DISABLE_XET', '1')
    os.environ.setdefault('HF_HUB_DOWNLOAD_TIMEOUT', '60')
    os.environ.setdefault('TOKENIZERS_PARALLELISM', 'false')
RATE = 24000
PHASES = ('recognize', 'translate', 'render')

@dataclass
class Config:
    source: str
    output: Path
    model: str = 'Helsinki-NLP/opus-mt-zh-vi'
    whisper: str = 'small'
    keep_music: bool = True
    music_mode: str = 'demucs'
    burn: bool = True
    export_clean: bool = True
    keep_resolution: bool = False
    hw_encode: bool = True
    music_volume: float = 0.35
    mask_percent: int = 0  # optional fixed bottom band, not OCR
    cookies_file: Path | None = None
    translator: str = 'marian'
    translator_model: str = ''
    translator_base_url: str = ''
    translator_style: str = 'movie'
    translator_api_key: str = ''
    translator_context: str = ''
    translator_series: str = ''
    translator_vision: bool = True
    translator_proofread: bool = True
    review_subtitles: bool = False
    voice: str = DEFAULT_VOICE
    speaker_id: int = 0
    voice_speed: float = DEFAULT_VOICE_SPEED
    tts_provider: str = 'piper'
    tts_voice: str = ''
    tts_pitch: int = DEFAULT_VOICE_PITCH
    tts_api_key: str = ''
    vieneu_mode: str = DEFAULT_VIENEU_MODE

    def __post_init__(self):
        select_voice(self.voice, self.speaker_id)
        self.voice_speed = normalize_voice_speed(self.voice_speed)
        if self.tts_provider not in TTS_PROVIDERS:
            raise ValueError(f'Bộ tạo giọng đọc không hợp lệ: {self.tts_provider}')
        self.tts_pitch = normalize_voice_pitch(self.tts_pitch)
        self.vieneu_mode = normalize_vieneu_mode(self.vieneu_mode)
        if self.tts_provider != 'piper':
            self.tts_voice = select_online_voice(self.tts_provider, self.tts_voice)[0]
        if self.music_mode not in MUSIC_MODES:
            raise ValueError(f'Chế độ nhạc nền không hợp lệ: {self.music_mode}')
        if not self.keep_music:
            self.music_mode = 'off'
        elif self.music_mode == 'off':
            self.keep_music = False

@dataclass
class Segment:
    start: float
    end: float
    zh: str
    vi: str = ''

class Cancelled(Exception):
    pass

def optional_tool(name: str) -> str | None:
    for folder in (ROOT / 'tools' / 'bin', ROOT.parent / 'tools' / 'bin', ROOT / 'tools'):
        for suffix in ('.exe', ''):
            path = folder / (name + suffix)
            if path.is_file():
                return str(path)
    return shutil.which(name)


def tool(name: str) -> str:
    result = optional_tool(name)
    if not result:
        raise RuntimeError(f'Không tìm thấy {name}. Cài FFmpeg hoặc đặt file vào tools/bin.')
    return result

MARIAN_REQUIRED_FILES = ('config.json', 'source.spm', 'target.spm', 'vocab.json')
MARIAN_WEIGHTS = ('model.safetensors', 'pytorch_model.bin')

WHISPER_MODELS = {
    'tiny': 'Systran/faster-whisper-tiny',
    'tiny.en': 'Systran/faster-whisper-tiny.en',
    'base': 'Systran/faster-whisper-base',
    'base.en': 'Systran/faster-whisper-base.en',
    'small': 'Systran/faster-whisper-small',
    'small.en': 'Systran/faster-whisper-small.en',
    'medium': 'Systran/faster-whisper-medium',
    'medium.en': 'Systran/faster-whisper-medium.en',
    'large-v1': 'Systran/faster-whisper-large-v1',
    'large-v2': 'Systran/faster-whisper-large-v2',
    'large-v3': 'Systran/faster-whisper-large-v3',
    'turbo': 'mobiuslabsgmbh/faster-whisper-large-v3-turbo',
}
WHISPER_REQUIRED_FILES = ('config.json', 'tokenizer.json')
WHISPER_VOCAB_FILES = ('vocabulary.txt', 'vocabulary.json')
WHISPER_MIN_MODEL_BYTES = 1_000_000


def _missing_marian_files(folder: Path) -> list[str]:
    def usable(name: str) -> bool:
        path = folder / name
        try:
            return path.is_file() and path.stat().st_size > 0
        except FileNotFoundError:
            return False

    missing = [name for name in MARIAN_REQUIRED_FILES if not usable(name)]
    for name in MARIAN_WEIGHTS:
        if usable(name):
            return missing
        index = folder / f'{name}.index.json'
        if not index.is_file():
            continue
        try:
            shards = set(json.loads(index.read_text(encoding='utf-8'))['weight_map'].values())
        except (ValueError, KeyError, AttributeError, TypeError):
            continue
        if shards and all(isinstance(shard, str) and usable(shard) for shard in shards):
            return missing
    return [*missing, 'trọng số PyTorch/Safetensors']


def _marian_model_dir(model: str, log: Callable[[str], None], *, force: bool = False) -> Path:
    folder = Path(model)
    if folder.is_dir():
        missing = _missing_marian_files(folder)
        if missing:
            raise RuntimeError(f'Thư mục MarianMT {folder} thiếu tệp hoặc có tệp rỗng: {", ".join(missing)}.')
        return folder

    from huggingface_hub import constants, snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    cached = None
    missing = []
    if not force:
        try:
            cached = Path(snapshot_download(model, local_files_only=True))
            missing = _missing_marian_files(cached)
        except LocalEntryNotFoundError:
            pass
        except OSError as exc:
            raise RuntimeError(f'MarianMT không đọc được bộ nhớ đệm của {model}: {exc}') from exc
        if cached is not None and not missing:
            log('MarianMT: dùng mô hình đã lưu.')
            return cached

    detail = (
        'Tệp trong bộ nhớ đệm bị hỏng, tải lại sạch.' if force
        else f'Thiếu tệp hoặc có tệp rỗng: {", ".join(missing)}.' if missing
        else 'Chưa có mô hình trong bộ nhớ đệm.'
    )
    if constants.HF_HUB_OFFLINE:
        raise RuntimeError(f'MarianMT chưa sẵn sàng để chạy offline. {detail} Kết nối Internet để tải mô hình một lần.')

    log(f'MarianMT: đang tải mô hình {model}. {detail}')
    try:
        # A zero-byte file can still be registered in the Hub cache.
        force_download = force or (cached is not None and any(
            path.is_file() and path.stat().st_size == 0
            for path in (cached / name for name in (*MARIAN_REQUIRED_FILES, *MARIAN_WEIGHTS))
        ))
        folder = Path(snapshot_download(
            model,
            allow_patterns=('*.json', '*.spm', 'model*.safetensors', 'pytorch_model*.bin'),
            force_download=force_download, max_workers=2,
        ))
        missing = _missing_marian_files(folder)
    except (OSError, RuntimeError, ValueError) as exc:
        raise RuntimeError(
            f'Không tải được MarianMT {model}. {detail} '
            f'Kiểm tra kết nối Hugging Face, dung lượng và quyền ghi bộ nhớ đệm. Chi tiết: {exc}'
        ) from exc
    if missing:
        raise RuntimeError(
            f'MarianMT chưa tải đủ tệp: {", ".join(missing)}. '
            f'Kiểm tra kết nối Hugging Face và bộ nhớ đệm tại {folder}.'
        )
    return folder


def _whisper_repo_id(model_name: str) -> str:
    if model_name in WHISPER_MODELS:
        return WHISPER_MODELS[model_name]
    try:
        from faster_whisper.utils import _MODELS
        if model_name in _MODELS:
            return _MODELS[model_name]
    except Exception:
        pass
    return model_name


def _missing_whisper_files(folder: Path) -> list[str]:
    def usable(name: str, min_size: int = 1) -> bool:
        path = folder / name
        try:
            return path.is_file() and path.stat().st_size >= min_size
        except OSError:
            return False

    missing = [name for name in WHISPER_REQUIRED_FILES if not usable(name)]
    if not usable('model.bin', WHISPER_MIN_MODEL_BYTES):
        missing.append('model.bin')
    if not any(usable(name) for name in WHISPER_VOCAB_FILES):
        missing.append('vocabulary.txt')
    return missing


def _ct2_model_path(folder: Path) -> str:
    """Return an ASCII-safe path on Windows when the cache path contains non-ASCII characters."""
    text = str(folder)
    if sys.platform == 'win32' and not text.isascii():
        try:
            import ctypes
            buf = ctypes.create_unicode_buffer(max(260, len(text) + 16))
            length = ctypes.windll.kernel32.GetShortPathNameW(text, buf, len(buf))
            if 0 < length < len(buf):
                return buf.value
        except Exception:
            pass
    return text


def _whisper_model_dir(
    model_name: str,
    log: Callable[[str], None],
    stage: Callable[[str], None] | None = None,
    *,
    force: bool = False,
) -> Path:
    folder = Path(model_name)
    if folder.is_dir():
        missing = _missing_whisper_files(folder)
        if missing:
            raise RuntimeError(f'Thư mục Whisper {folder} thiếu tệp hoặc tệp bị lỗi: {", ".join(missing)}.')
        return folder

    from huggingface_hub import constants, snapshot_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    repo_id = _whisper_repo_id(model_name)
    cached = None
    missing = []
    if not force:
        try:
            cached = Path(snapshot_download(repo_id, local_files_only=True))
            missing = _missing_whisper_files(cached)
        except LocalEntryNotFoundError:
            pass
        except OSError as exc:
            raise RuntimeError(f'Whisper không đọc được bộ nhớ đệm của {repo_id}: {exc}') from exc
        if cached is not None and not missing:
            log(f'Whisper {model_name}: dùng mô hình đã lưu.')
            return cached

    detail = (
        f'Thiếu tệp hoặc tệp bị hỏng: {", ".join(missing)}.'
        if missing
        else ('Tải lại mô hình do tệp bị hỏng.' if force else 'Chưa có mô hình trong bộ nhớ đệm.')
    )
    if constants.HF_HUB_OFFLINE:
        raise RuntimeError(
            f'Whisper {model_name} chưa sẵn sàng để chạy offline. {detail} '
            'Kết nối Internet để tải mô hình một lần.'
        )

    if stage:
        stage(f'Whisper {model_name} · Tải mô hình')
    log(f'Whisper {model_name}: đang tải mô hình {repo_id}. {detail}')
    patterns = ('config.json', 'preprocessor_config.json', 'model.bin', 'tokenizer.json', 'vocabulary.*')
    # Force re-download if an existing cached snapshot already has a corrupt or truncated file.
    need_force = force or (cached is not None and bool(missing))
    last_error: Exception | None = None
    for attempt in range(2):
        try:
            folder = Path(snapshot_download(
                repo_id,
                allow_patterns=patterns,
                force_download=need_force or attempt > 0,
                max_workers=2,
            ))
            missing = _missing_whisper_files(folder)
            if not missing:
                return folder
            need_force = True
        except (OSError, RuntimeError, ValueError) as exc:
            last_error = exc
            need_force = True
    if last_error is not None:
        raise RuntimeError(
            f'Không tải được Whisper {model_name} ({repo_id}). {detail} '
            f'Kiểm tra kết nối Hugging Face, dung lượng đĩa và Windows Defender. Chi tiết: {last_error}'
        ) from last_error
    raise RuntimeError(
        f'Whisper {model_name} chưa tải đủ tệp hợp lệ: {", ".join(missing)}. '
        f'Kiểm tra kết nối Hugging Face, dung lượng ổ đĩa hoặc thư mục {folder}.'
    )


def timestamp(seconds: float) -> str:
    ms = max(0, round(seconds * 1000))
    h, ms = divmod(ms, 3600000)
    m, ms = divmod(ms, 60000)
    s, ms = divmod(ms, 1000)
    return f'{h:02}:{m:02}:{s:02},{ms:03}'

def write_srt(path: Path, rows: list[Segment], field: str) -> None:
    with path.open('w', encoding='utf-8-sig', newline='\n') as f:
        index = 0
        for s in rows:
            line = re.sub(r'\s+', ' ', getattr(s, field)).strip()
            if not line:
                continue
            index += 1
            f.write(f'{index}\n{timestamp(s.start)} --> {timestamp(s.end)}\n{line}\n\n')

def normalize_segments(rows: list[Segment], duration: float) -> list[Segment]:
    result = []
    for s in sorted(rows, key=lambda x: x.start):
        start = max(0, s.start, result[-1].end if result else 0)
        end = min(duration, s.end)
        if end - start >= 0.08 and s.zh.strip():
            result.append(Segment(start, end, s.zh.strip(), s.vi))
    return result

def atempo_filters(factor: float) -> str:
    if not math.isfinite(factor) or factor <= 0:
        raise ValueError('Tốc độ giọng đọc phải là số dương hữu hạn.')
    filters = []
    while factor > 2:
        filters.append('atempo=2.0')
        factor /= 2
    while factor < 0.5:
        filters.append('atempo=0.5')
        factor *= 2
    filters.append(f'atempo={factor:.8f}')
    return ','.join(filters)

def silence(out: wave.Wave_write, frames: int) -> None:
    chunk = b'\x00' * (RATE * 2)
    while frames > 0:
        n = min(frames, RATE)
        out.writeframesraw(chunk[:n * 2])
        frames -= n

def _media_duration(stream: dict, info: dict) -> float:
    for value in (stream.get('duration'), (info.get('format') or {}).get('duration')):
        try:
            seconds = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(seconds) and seconds > 0:
            return seconds
    raise RuntimeError('FFprobe không đọc được thời lượng hợp lệ của video.')


def _check_audio_space(work: Path, duration: float, keep_music: bool):
    # The 44.1 kHz stereo PCM files are larger than the 24 kHz mono voice track.
    stereo_bytes = 44100 * 2 * 2
    if duration > (0xffffffff - 36) / stereo_bytes:
        raise RuntimeError('Thời lượng vượt giới hạn tệp WAV 32-bit. Kiểm tra thời lượng hoặc cắt video ngắn hơn.')
    # original.wav, audio_mix.wav, voice_vi.wav and optionally background.wav.
    # Stems, video output, and first-use model downloads require additional space.
    required = math.ceil(duration * ((2 + int(keep_music)) * stereo_bytes + RATE * 2))
    free = shutil.disk_usage(work).free
    if required > free:
        raise RuntimeError(
            f'Không đủ dung lượng cho âm thanh. Cần ít nhất {math.ceil(required / 1048576)} MiB, '
            f'còn {free // 1048576} MiB. Chọn thư mục trên ổ khác hoặc giải phóng dung lượng.'
        )


def _render_size(stream: dict, *, keep_resolution: bool = False) -> tuple[int, int]:
    width, height = stream.get('width'), stream.get('height')
    if not all(isinstance(size, int) and size > 0 for size in (width, height)):
        raise RuntimeError('FFprobe không đọc được chiều rộng hoặc chiều cao của video.')

    rotations = [entry.get('rotation') for entry in (stream.get('side_data_list') or ())]
    rotations.append((stream.get('tags') or {}).get('rotate'))
    for value in rotations:
        try:
            rotation = float(value)
        except (TypeError, ValueError, OverflowError):
            continue
        if math.isfinite(rotation):
            if abs(round(rotation)) % 180 == 90:
                width, height = height, width
            break

    max_w, max_h = (1080, 1920) if height > width else ((1080, 1080) if height == width else (1920, 1080))
    if not keep_resolution:
        return max_w, max_h
    scale = min(1.0, max_w / width, max_h / height)
    out_w = max(2, int(width * scale) // 2 * 2)
    out_h = max(2, int(height * scale) // 2 * 2)
    return out_w, out_h


_URL_RE = re.compile(r'https?://[^\s<>"\'`]+')
_URL_TRAILING = '.,;:!?)]}。，！？；：\'\"»》】）'


def extract_source(raw: str) -> str:
    """Return a local path or extract an embedded HTTP(S) URL from share text."""
    cleaned = raw.strip().strip('"').strip()
    if not cleaned:
        return ''
    if urlparse(cleaned).scheme in ('http', 'https'):
        return cleaned
    try:
        if Path(cleaned).expanduser().is_file():
            return cleaned
    except OSError:
        pass
    match = _URL_RE.search(cleaned)
    if match:
        candidate = match.group(0).rstrip(_URL_TRAILING)
        if urlparse(candidate).scheme in ('http', 'https') and urlparse(candidate).netloc:
            return candidate
    return cleaned


def _wav_duration(path: Path) -> float | None:
    try:
        with wave.open(str(path), 'rb') as wav:
            rate = wav.getframerate()
            return wav.getnframes() / rate if rate > 0 else 0.0
    except (OSError, wave.Error, EOFError):
        return None


def _read_pcm_at_rate(path: Path, target_rate: int, max_frames: int) -> bytes | None:
    """Read mono 16-bit PCM and resample in memory to avoid per-segment ffmpeg spawns."""
    try:
        with wave.open(str(path), 'rb') as wav:
            if wav.getnchannels() != 1 or wav.getsampwidth() != 2:
                return None
            src_rate = wav.getframerate()
            if src_rate <= 0:
                return None
            nframes = wav.getnframes()
            if nframes <= 0 or max_frames <= 0:
                return b''
            if src_rate == target_rate:
                return wav.readframes(min(nframes, max_frames))
            raw = wav.readframes(nframes)
    except (OSError, wave.Error, EOFError):
        return None

    out_len = min(max_frames, max(1, round(nframes * target_rate / src_rate)))
    try:
        import numpy as np
        src = np.frombuffer(raw, dtype='<i2').astype(np.float32)
        if src.size == 0:
            return b''
        if src.size == 1:
            return np.full(out_len, int(src[0]), dtype='<i2').tobytes()
        x_old = np.linspace(0.0, 1.0, src.size, endpoint=True, dtype=np.float32)
        x_new = np.linspace(0.0, 1.0, out_len, endpoint=True, dtype=np.float32)
        resampled = np.rint(np.interp(x_new, x_old, src)).clip(-32768, 32767).astype('<i2')
        return resampled.tobytes()
    except ImportError:
        from array import array
        src_arr = array('h')
        src_arr.frombytes(raw)
        if sys.byteorder != 'little':
            src_arr.byteswap()
        src_len = len(src_arr)
        if src_len == 0:
            return b''
        if src_len == 1:
            out_arr = array('h', [src_arr[0]] * out_len)
        else:
            step = (src_len - 1) / max(1, out_len - 1)
            out_arr = array('h')
            for idx in range(out_len):
                pos = idx * step
                lo = int(pos)
                hi = min(src_len - 1, lo + 1)
                frac = pos - lo
                val = round(src_arr[lo] + (src_arr[hi] - src_arr[lo]) * frac)
                out_arr.append(max(-32768, min(32767, val)))
        if sys.byteorder != 'little':
            out_arr.byteswap()
        return out_arr.tobytes()


def _whisper_cpu_threads() -> int:
    return max(4, min(12, os.cpu_count() or 4))


def _demucs_jobs() -> int:
    return max(1, min(4, (os.cpu_count() or 2) // 2))


_CPU_VIDEO_ENCODER = (
    'CPU libx264 (veryfast)',
    ['-c:v', 'libx264', '-preset', 'veryfast', '-crf', '21', '-pix_fmt', 'yuv420p'],
)
_HW_VIDEO_CANDIDATES = (
    ('h264_nvenc', 'NVIDIA NVENC (GPU)', ['-c:v', 'h264_nvenc', '-preset', 'p4', '-rc', 'vbr', '-cq', '22', '-b:v', '0', '-pix_fmt', 'yuv420p']),
    ('h264_qsv', 'Intel QuickSync (GPU)', ['-c:v', 'h264_qsv', '-preset', 'veryfast', '-global_quality', '22', '-pix_fmt', 'nv12']),
    ('h264_amf', 'AMD AMF (GPU)', ['-c:v', 'h264_amf', '-quality', 'speed', '-rc', 'cqp', '-qp_i', '22', '-qp_p', '22', '-pix_fmt', 'yuv420p']),
)
_ENCODER_CACHE: dict[str, tuple[str, list[str]]] = {}


def _detect_video_encoder(ffmpeg: str, env: dict[str, str], *, allow_hw: bool = True) -> tuple[str, list[str]]:
    """Auto-detect a working GPU H.264 hardware encoder, falling back safely to CPU veryfast."""
    if not allow_hw or os.environ.get('DORA_HW_ENCODE', '1').strip() in ('0', 'false', 'no'):
        return _CPU_VIDEO_ENCODER[0], list(_CPU_VIDEO_ENCODER[1])
    cached = _ENCODER_CACHE.get(ffmpeg)
    if cached is not None:
        return cached[0], list(cached[1])
    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        listed = subprocess.run(
            [ffmpeg, '-hide_banner', '-encoders'],
            capture_output=True, text=True, encoding='utf-8', errors='replace',
            timeout=10, creationflags=flags, env=env,
        )
        available = listed.stdout if listed.returncode == 0 else ''
    except (OSError, subprocess.TimeoutExpired):
        return _CPU_VIDEO_ENCODER[0], list(_CPU_VIDEO_ENCODER[1])

    for codec, label, args in _HW_VIDEO_CANDIDATES:
        if codec not in available:
            continue
        try:
            probe = subprocess.run(
                [
                    ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin',
                    '-f', 'lavfi', '-i', 'color=c=black:s=256x256:d=0.04:r=25',
                    '-frames:v', '1', *args, '-f', 'null', '-',
                ],
                capture_output=True, timeout=6, creationflags=flags, env=env,
            )
            if probe.returncode == 0:
                _ENCODER_CACHE[ffmpeg] = (label, list(args))
                return label, list(args)
        except (OSError, subprocess.TimeoutExpired):
            continue
    _ENCODER_CACHE[ffmpeg] = _CPU_VIDEO_ENCODER
    return _CPU_VIDEO_ENCODER[0], list(_CPU_VIDEO_ENCODER[1])


def _subtitle_style(tw: int, th: int, mask_percent: int) -> str:
    """Choose libass subtitle sizing suited for portrait, square, or landscape output."""
    # For SRT input libass defaults to PlayResY=288, so FontSize and MarginV scale with height.
    if th > tw:
        font_size, margin_h, default_margin_v = 12, 16, 36
    elif th == tw:
        font_size, margin_h, default_margin_v = 14, 20, 20
    else:
        font_size, margin_h, default_margin_v = 16, 24, 18
    margin_v = max(10, round(288 * mask_percent / 100 * 0.25)) if mask_percent > 0 else default_margin_v
    return (
        f'FontName=Arial,FontSize={font_size},Outline=2,Shadow=0,Alignment=2,'
        f'MarginL={margin_h},MarginR={margin_h},MarginV={margin_v}'
    )


def new_destination(output: Path) -> Path:
    try:
        output.mkdir(parents=True, exist_ok=True)
        prefix = 'DoRa_' + time.strftime('%Y%m%d_%H%M%S') + '_'
        return Path(tempfile.mkdtemp(prefix=prefix, dir=output.resolve()))
    except OSError as exc:
        raise RuntimeError(
            f'Không tạo được thư mục kết quả "{output}" ({exc}). '
            'Nếu đang chọn Videos/Documents/Desktop bị Windows Defender chặn, '
            'hãy chọn thư mục khác như C:\\DoRaStudio hoặc D:\\DoRaStudio.'
        ) from exc


_THINK_RE = re.compile(r'<think>.*?</think>', re.DOTALL | re.IGNORECASE)
_FENCE_RE = re.compile(r'```(?:json)?\s*(.*?)\s*```', re.DOTALL | re.IGNORECASE)


def _strip_secret_env(env: dict[str, str]) -> dict[str, str]:
    for key in ('OPENAI_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'DORA_TRANSLATOR_API_KEY', 'DORA_TTS_API_KEY'):
        env.pop(key, None)
    return env


def _select_keyframe_indices(rows: list[Segment], max_frames: int = LLM_MAX_VISION_FRAMES) -> list[int]:
    n = len(rows)
    if n <= 0 or max_frames <= 0:
        return []
    if n <= max_frames:
        return list(range(n))
    # Always include start, end, largest scene-gap transitions, plus evenly spaced coverage.
    chosen: set[int] = {0, n - 1}
    gap_budget = max(0, max_frames // 3)
    if gap_budget > 0 and n > 2:
        gaps = sorted(
            ((rows[i].start - rows[i - 1].end, i) for i in range(1, n)),
            key=lambda pair: pair[0],
            reverse=True,
        )
        for gap, idx in gaps:
            if len(chosen) >= 2 + gap_budget:
                break
            if gap >= 0.6:
                chosen.add(idx)
    remaining = max_frames - len(chosen)
    if remaining > 0:
        step = (n - 1) / max(1, max_frames - 1)
        for k in range(max_frames):
            if len(chosen) >= max_frames:
                break
            chosen.add(min(n - 1, round(k * step)))
    if len(chosen) < max_frames:
        for idx in range(n):
            if len(chosen) >= max_frames:
                break
            chosen.add(idx)
    return sorted(chosen)[:max_frames]


def _extract_segment_keyframes(
    ffmpeg: str,
    env: dict[str, str],
    source_path: str | Path,
    rows: list[Segment],
    work_dir: Path,
    *,
    max_frames: int = LLM_MAX_VISION_FRAMES,
    max_total_bytes: int = 1_200_000,
    max_seconds: float = 18.0,
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
) -> list[tuple[int, bytes]]:
    src = Path(source_path)
    if not src.is_file() or not rows:
        return []
    indices = _select_keyframe_indices(rows, max_frames=max_frames)
    if not indices:
        return []
    out_dir = work_dir / '_frames'
    out_dir.mkdir(parents=True, exist_ok=True)
    frames: list[tuple[int, bytes]] = []
    total_bytes = 0
    deadline = time.monotonic() + max_seconds
    no_win = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    try:
        for idx in indices:
            if stop and stop.is_set():
                raise Cancelled('Đã yêu cầu dừng.')
            if time.monotonic() >= deadline or total_bytes >= max_total_bytes:
                break
            seg = rows[idx]
            mid = max(0.0, (seg.start + seg.end) / 2.0)
            frame_file = out_dir / f'f_{idx + 1}.jpg'
            try:
                proc = subprocess.run(
                    [
                        ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                        '-ss', f'{mid:.3f}', '-i', str(src),
                        '-frames:v', '1', '-vf', "scale='min(384,iw)':-2",
                        '-q:v', '7', str(frame_file),
                    ],
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    timeout=5, creationflags=no_win, env=env,
                )
                if proc.returncode == 0 and frame_file.is_file():
                    data = frame_file.read_bytes()
                    if data and total_bytes + len(data) <= max_total_bytes:
                        frames.append((idx + 1, data))
                        total_bytes += len(data)
            except (OSError, subprocess.TimeoutExpired):
                continue
            finally:
                frame_file.unlink(missing_ok=True)
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)
    if frames and log:
        log(f'Đã trích {len(frames)} khung hình tại các câu thoại (~{max(1, round(total_bytes / 1024))} KB) cho AI phân tích bối cảnh & chữ trên hình.')
    return frames


def _build_analysis_prompt(
    rows: list[Segment],
    style: str,
    *,
    title: str = '',
    user_context: str = '',
    series_memory: dict | None = None,
    frame_ids: list[int] | None = None,
) -> tuple[str, str]:
    _, style_guide = TRANSLATION_STYLES.get(style, TRANSLATION_STYLES['movie'])
    vision_note = (
        '\nBạn ĐƯỢC ĐÍNH KÈM các ảnh khung hình chụp ngay tại thời điểm các câu thoại (ghi chú [Khung hình câu #id]). '
        'Hãy quan sát kỹ hình ảnh để:\n'
        '- Xác định giới tính, độ tuổi, trang phục, bối cảnh (cổ trang/hiện đại/học đường/gia đình) và AI đang nói với AI.\n'
        '- Đọc PHỤ ĐỀ TIẾNG TRUNG IN CỨNG TRÊN HÌNH (nếu có) để phát hiện và sửa chính xác những chữ Whisper nghe nhầm đồng âm hoặc sai tên riêng!'
        if frame_ids else ''
    )
    system_prompt = (
        'Bạn là đạo diễn biên dịch phụ đề phim & lồng tiếng Trung–Việt. '
        'Trước khi dịch từng câu, hãy đọc TOÀN BỘ kịch bản tiếng Trung dưới đây để lập HỒ SƠ KỊCH BẢN chuẩn xác.\n'
        f'{style_guide}{vision_note}\n'
        'Nhiệm vụ bắt buộc:\n'
        '1. Nắm mạch truyện từ đầu đến cuối để xác định đúng thể loại, sắc thái và bối cảnh.\n'
        '2. Xác định rõ từng nhân vật (giới tính, vai vế, quan hệ với nhau) và chốt QUY ƯỚC XƯNG HÔ TIẾNG VIỆT cố định '
        '(ví dụ: nam chính gọi nữ chính là gì, đệ tử gọi sư phụ là gì, không để nhảy xưng hô giữa chừng).\n'
        '3. Nếu có "series_memory" hoặc "user_context", PHẢI ưu tiên giữ nhất quán tên riêng và xưng hô đã quy ước.\n'
        '4. Rà các chỗ nhận diện giọng nói (Whisper) nghe nhầm đồng âm tiếng Trung (như 他/她/它, tên riêng, thuật ngữ) '
        '— đặc biệt đối chiếu với chữ phụ đề in trên khung hình nếu có — và liệt kê vào "asr_fixes" (chỉ ghi các ID thật sự nghi sai).\n'
        '5. Chỉ xuất DUY NHẤT một đối tượng JSON hợp lệ theo định dạng:\n'
        '{"summary": "Tóm tắt 2-3 câu", "genre": "Thể loại", '
        '"characters": [{"name": "Tên/Vai", "gender": "Nam/Nữ", "role": "Vai trò", "pronouns": "Cách xưng hô cụ thể"}], '
        '"pronoun_rules": ["Quy tắc xưng hô 1", "Quy tắc xưng hô 2"], '
        '"glossary": {"Tên gốc/Thuật ngữ": "Bản Việt thống nhất"}, '
        '"asr_fixes": {"12": "Chữ Trung chuẩn hoặc nghĩa đúng"}}'
    )
    payload: dict = {}
    if title:
        payload['video_title'] = title[:240]
    if user_context:
        payload['user_context'] = user_context[:600]
    if series_memory:
        mem: dict = {}
        if series_memory.get('name'):
            mem['series'] = series_memory['name']
        if series_memory.get('characters'):
            mem['characters'] = series_memory['characters'][:20]
        if series_memory.get('pronoun_rules'):
            mem['pronoun_rules'] = series_memory['pronoun_rules'][:15]
        if series_memory.get('glossary'):
            mem['glossary'] = dict(list(series_memory['glossary'].items())[-60:])
        if mem:
            payload['series_memory'] = mem
    if frame_ids:
        payload['attached_frame_segment_ids'] = frame_ids
    # Include full script (capped cleanly for extremely long videos).
    payload['script'] = [
        {'id': idx + 1, 't': round(seg.start, 1), 'zh': seg.zh}
        for idx, seg in enumerate(rows[:300])
    ]
    user_prompt = (
        'Phân tích toàn bộ kịch bản tiếng Trung sau và trả về JSON Hồ sơ kịch bản:\n'
        + json.dumps(payload, ensure_ascii=False)
    )
    return system_prompt, user_prompt


def _parse_script_bible(raw: str) -> dict:
    text = _extract_json_text(raw)
    data = _loads_lenient_json(text)
    if not isinstance(data, dict):
        start_obj, end_obj = text.find('{'), text.rfind('}')
        if 0 <= start_obj < end_obj:
            data = _loads_lenient_json(text[start_obj:end_obj + 1])
    if not isinstance(data, dict):
        return {}
    bible: dict = {}
    for key in ('summary', 'genre'):
        if isinstance(data.get(key), str) and data[key].strip():
            bible[key] = re.sub(r'\s+', ' ', data[key]).strip()[:400]
    chars_out = []
    if isinstance(data.get('characters'), list):
        for item in data['characters'][:30]:
            if isinstance(item, dict):
                entry = {}
                for f in ('name', 'gender', 'role', 'pronouns'):
                    v = item.get(f)
                    if isinstance(v, str) and v.strip():
                        entry[f] = re.sub(r'\s+', ' ', v).strip()[:140]
                if entry.get('name'):
                    chars_out.append(entry)
    if chars_out:
        bible['characters'] = chars_out
    rules_out = []
    if isinstance(data.get('pronoun_rules'), list):
        for rule in data['pronoun_rules'][:25]:
            if isinstance(rule, str) and rule.strip():
                rules_out.append(re.sub(r'\s+', ' ', rule).strip()[:180])
    if rules_out:
        bible['pronoun_rules'] = rules_out
    gloss_out: dict[str, str] = {}
    if isinstance(data.get('glossary'), dict):
        for k, v in data['glossary'].items():
            if isinstance(k, str) and isinstance(v, str):
                ck, cv = k.strip(), re.sub(r'\s+', ' ', v).strip()
                if ck and cv and len(ck) <= 40 and len(cv) <= 60:
                    gloss_out[ck] = cv
    if gloss_out:
        bible['glossary'] = gloss_out
    fixes_out: dict[int, str] = {}
    if isinstance(data.get('asr_fixes'), dict):
        for k, v in data['asr_fixes'].items():
            if isinstance(v, str) and v.strip():
                try:
                    sid = int(str(k).strip().lstrip('#'))
                except ValueError:
                    continue
                fixes_out[sid] = re.sub(r'\s+', ' ', v).strip()[:160]
    if fixes_out:
        bible['asr_fixes'] = fixes_out
    return bible


def _build_translation_prompt(
    batch: list[tuple[int, Segment]],
    style: str,
    prev_context: list[tuple[str, str]],
    glossary: dict[str, str],
    *,
    next_context: list[str] | None = None,
    script_bible: dict | None = None,
    user_context: str = '',
    title: str = '',
    strict_retry: bool = False,
) -> tuple[str, str]:
    _, style_guide = TRANSLATION_STYLES.get(style, TRANSLATION_STYLES['movie'])
    system_prompt = (
        'Bạn là biên dịch viên chuyên nghiệp dịch phụ đề và kịch bản lồng tiếng từ tiếng Trung sang tiếng Việt.\n'
        f'{style_guide}\n'
        'Quy tắc bắt buộc:\n'
        '1. Dịch theo NGỮ CẢNH XUYÊN SUỐT cả đoạn hội thoại, hồ sơ kịch bản (script_bible), câu trước (previous_lines) '
        'và câu tiếp theo (upcoming_lines) — tuyệt đối không dịch máy từng từ hay dịch cứng kiểu chữ Hán.\n'
        '2. Tuân thủ NGHIÊM NGẶT bảng nhân vật, quy tắc xưng hô (pronoun_rules), ghi chú người dùng (user_context) '
        'và bảng từ điển (glossary) để xưng hô & tên riêng nhất quán 100% từ đầu đến cuối.\n'
        '3. Đầu vào tiếng Trung được nhận diện từ giọng nói (Whisper) nên có thể bị nghe nhầm từ đồng âm hoặc cắt dở 1 câu '
        'sang 2 đoạn liên tiếp: hãy tham chiếu "asr_fixes" và ngữ cảnh xung quanh để dịch ĐÚNG Ý GỐC và nối mạch câu tự nhiên '
        '(vẫn giữ đúng từng "id").\n'
        '4. Căn độ dài câu tiếng Việt gọn gàng theo thời lượng "sec" (giây) và gợi ý "max_words" (số âm tiết tối đa) '
        'để giọng đọc AI lồng tiếng tự nhiên, không bị đọc dồn quá nhanh.\n'
        '5. Giữ nguyên đủ mọi "id" trong danh sách đầu vào, không gộp câu, không bỏ sót, không đổi thứ tự.\n'
        '6. Chỉ trả về tiếng Việt tự nhiên để đọc thành tiếng (không để sót chữ Hán, không ghi chú giải thích trong ngoặc).\n'
        '7. Chỉ xuất DUY NHẤT một đối tượng JSON hợp lệ theo định dạng:\n'
        '{"items": [{"id": 1, "vi": "Lời dịch tiếng Việt"}], "glossary": {"Tên gốc": "Tên Việt"}}'
    )
    if strict_retry:
        system_prompt += (
            '\nQUAN TRỌNG: Lần trước thiếu ID hoặc sai định dạng JSON. '
            'Hãy trả về ĐÚNG JSON thuần túy (không markdown, không văn bản thừa) với ĐẦY ĐỦ tất cả ID được yêu cầu.'
        )

    payload: dict = {}
    if title:
        payload['video_title'] = title[:240]
    if user_context:
        payload['user_context'] = user_context[:600]
    if script_bible:
        sb: dict = {}
        for field in ('summary', 'genre', 'characters', 'pronoun_rules'):
            if script_bible.get(field):
                sb[field] = script_bible[field]
        batch_ids = {seg_id for seg_id, _ in batch}
        asr_fixes = script_bible.get('asr_fixes')
        if isinstance(asr_fixes, dict):
            local_fixes = {str(k): v for k, v in asr_fixes.items() if k in batch_ids}
            if local_fixes:
                sb['asr_fixes'] = local_fixes
        if sb:
            payload['script_bible'] = sb
    if glossary:
        payload['glossary'] = dict(list(glossary.items())[-60:])
    if prev_context:
        payload['previous_lines'] = [{'zh': zh, 'vi': vi} for zh, vi in prev_context[-LLM_LOOKBEHIND:]]
    if next_context:
        payload['upcoming_lines'] = list(next_context[:LLM_LOOKAHEAD])
    payload['segments'] = [
        {
            'id': seg_id,
            'sec': round(max(0.2, seg.end - seg.start), 2),
            'max_words': max(3, min(42, round(max(0.2, seg.end - seg.start) * 3.8))),
            'zh': seg.zh,
        }
        for seg_id, seg in batch
    ]
    user_prompt = (
        'Dịch danh sách câu tiếng Trung sau sang tiếng Việt theo đúng ngữ cảnh và trả về JSON:\n'
        + json.dumps(payload, ensure_ascii=False)
    )
    return system_prompt, user_prompt


def _build_proofread_prompt(
    batch: list[tuple[int, Segment]],
    style: str,
    script_bible: dict | None,
    glossary: dict[str, str],
    *,
    user_context: str = '',
) -> tuple[str, str]:
    _, style_guide = TRANSLATION_STYLES.get(style, TRANSLATION_STYLES['movie'])
    system_prompt = (
        'Bạn là biên tập viên hiệu đính phụ đề lồng tiếng Trung–Việt kỳ cựu.\n'
        f'{style_guide}\n'
        'Hãy đọc rà toàn bộ bản dịch nháp bên dưới và CHỈ SỬA những câu có ít nhất một lỗi sau:\n'
        '1. Lệch xưng hô giữa các nhân vật hoặc không khớp quy ước trong script_bible / user_context.\n'
        '2. Tên riêng/thuật ngữ chưa thống nhất với glossary.\n'
        '3. Dịch sát chữ Hán, văn phong sượng/máy móc hoặc bị hiểu sai nghĩa do Whisper nghe nhầm đồng âm.\n'
        '4. Câu tiếng Việt quá dài so với "max_words" (dễ khiến giọng đọc bị tua quá nhanh) — hãy rút gọn nhưng giữ trọn ý.\n'
        '5. Sót chữ Hán hoặc câu cụt/lặp ý khi bị ngắt từ câu liền kề.\n'
        'QUAN TRỌNG: Câu nào đã hay và chuẩn rồi thì KHÔNG CẦN đưa vào danh sách.\n'
        'Chỉ xuất DUY NHẤT JSON hợp lệ theo định dạng:\n'
        '{"fixes": [{"id": 12, "vi": "Câu tiếng Việt đã hiệu đính"}]}'
    )
    payload: dict = {}
    if user_context:
        payload['user_context'] = user_context[:600]
    if script_bible:
        sb = {k: script_bible[k] for k in ('summary', 'characters', 'pronoun_rules') if script_bible.get(k)}
        if sb:
            payload['script_bible'] = sb
    if glossary:
        payload['glossary'] = dict(list(glossary.items())[-60:])
    payload['draft'] = [
        {
            'id': seg_id,
            'sec': round(max(0.2, seg.end - seg.start), 2),
            'max_words': max(3, min(42, round(max(0.2, seg.end - seg.start) * 3.8))),
            'zh': seg.zh,
            'vi': seg.vi,
        }
        for seg_id, seg in batch
    ]
    user_prompt = (
        'Rà soát toàn bài bản dịch nháp sau và trả về JSON các câu cần chỉnh sửa:\n'
        + json.dumps(payload, ensure_ascii=False)
    )
    return system_prompt, user_prompt


def _parse_proofread_fixes(raw: str, valid_ids: set[int]) -> dict[int, str]:
    text = _extract_json_text(raw)
    data = _loads_lenient_json(text)
    if data is None:
        start_obj, end_obj = text.find('{'), text.rfind('}')
        if 0 <= start_obj < end_obj:
            data = _loads_lenient_json(text[start_obj:end_obj + 1])
    if data is None:
        return {}
    entries = None
    if isinstance(data, dict):
        for key in ('fixes', 'items', 'edits', 'corrections', 'updates'):
            if isinstance(data.get(key), list):
                entries = data[key]
                break
    elif isinstance(data, list):
        entries = data
    if not isinstance(entries, list):
        return {}
    fixes: dict[int, str] = {}
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        raw_id = None
        for id_key in ('id', 'index', 'segment_id', 'num'):
            if id_key in entry and entry[id_key] is not None:
                raw_id = entry[id_key]
                break
        raw_vi = None
        for text_key in ('vi', 'text', 'fixed', 'corrected', 'translation'):
            if isinstance(entry.get(text_key), str):
                raw_vi = entry[text_key]
                break
        if raw_id is None or raw_vi is None:
            continue
        try:
            seg_id = int(str(raw_id).strip())
        except (TypeError, ValueError):
            continue
        cleaned = re.sub(r'\s+', ' ', raw_vi).strip()
        if seg_id in valid_ids and cleaned and _has_spoken_text(cleaned) and not _is_untranslated_chinese(cleaned):
            fixes[seg_id] = cleaned
    return fixes


_TRAILING_COMMA_RE = re.compile(r',(\s*[}\]])')
_HAN_CHAR_RE = re.compile(r'[\u4e00-\u9fff]')
_VI_LATIN_RE = re.compile(r'[A-Za-zÀ-ỹ]')


def _is_untranslated_chinese(text: str) -> bool:
    han = len(_HAN_CHAR_RE.findall(text or ''))
    if han < 3:
        return False
    latin = len(_VI_LATIN_RE.findall(text or ''))
    return han > latin


def _extract_json_text(raw: str) -> str:
    text = (raw or '').lstrip('\ufeff').strip()
    text = _THINK_RE.sub('', text).strip()
    if '<think>' in text.lower():
        idx = text.lower().find('<think>')
        tail_brace = text.find('{', idx)
        tail_bracket = text.find('[', idx)
        starts = [p for p in (tail_brace, tail_bracket) if p >= 0]
        text = text[min(starts):].strip() if starts else text[:idx].strip()
    fence = _FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()
    return text


def _loads_lenient_json(candidate: str):
    cleaned = candidate.lstrip('\ufeff').strip()
    if not cleaned:
        return None
    for variant in (cleaned, _TRAILING_COMMA_RE.sub(r'\1', cleaned)):
        try:
            return json.loads(variant)
        except ValueError:
            pass
        try:
            return json.loads(variant, strict=False)
        except ValueError:
            pass
    return None


def _parse_translation_json(
    raw: str,
    *,
    expected_ids: list[int] | None = None,
) -> tuple[dict[int, str], dict[str, str]]:
    text = _extract_json_text(raw)
    data = _loads_lenient_json(text)
    if data is None:
        start_obj, end_obj = text.find('{'), text.rfind('}')
        start_arr, end_arr = text.find('['), text.rfind(']')
        candidates = []
        if 0 <= start_obj < end_obj:
            candidates.append(text[start_obj:end_obj + 1])
        if 0 <= start_arr < end_arr:
            candidates.append(text[start_arr:end_arr + 1])
        for candidate in candidates:
            data = _loads_lenient_json(candidate)
            if data is not None:
                break
    if data is None:
        if expected_ids and len(expected_ids) == 1:
            plain = re.sub(r'\s+', ' ', text).strip().strip('"\' ')
            if (plain and not plain.startswith(('{', '[')) and len(plain) <= 400
                    and _has_spoken_text(plain) and not _is_untranslated_chinese(plain)):
                return {expected_ids[0]: plain}, {}
        raise ValueError('Phản hồi AI không phải JSON hợp lệ.')

    items_raw = None
    glossary_raw = {}
    if isinstance(data, dict):
        for list_key in ('items', 'translations', 'segments', 'subtitles', 'results', 'data'):
            if isinstance(data.get(list_key), list):
                items_raw = data[list_key]
                break
        if isinstance(data.get('glossary'), dict):
            glossary_raw = data['glossary']
        if items_raw is None:
            # Handle flat {"1": "Xin chào", ...} or single {"id": 1, "vi": "..."} fallback
            if any(k in data for k in ('vi', 'text', 'translation', 'vietnamese')):
                items_raw = [data]
            else:
                flat: dict[int, str] = {}
                for k, v in data.items():
                    if isinstance(k, str) and k.strip().isdigit() and isinstance(v, str):
                        flat[int(k.strip())] = re.sub(r'\s+', ' ', v).strip()
                if flat:
                    return flat, {}
    elif isinstance(data, list):
        items_raw = data

    if not isinstance(items_raw, list):
        raise ValueError('JSON phản hồi thiếu danh sách "items".')

    mapped: dict[int, str] = {}
    positional_texts: list[str] = []
    for entry in items_raw:
        if isinstance(entry, str):
            positional_texts.append(re.sub(r'\s+', ' ', entry).strip())
            continue
        if not isinstance(entry, dict):
            continue
        raw_id = None
        for id_key in ('id', 'index', 'segment_id', 'num'):
            if id_key in entry and entry[id_key] is not None:
                raw_id = entry[id_key]
                break
        raw_vi = None
        for text_key in ('vi', 'text', 'translation', 'vietnamese', 'translated', 'content'):
            if isinstance(entry.get(text_key), str):
                raw_vi = entry[text_key]
                break
        if raw_vi is None:
            continue
        cleaned_vi = re.sub(r'\s+', ' ', raw_vi).strip()
        positional_texts.append(cleaned_vi)
        if raw_id is None:
            continue
        try:
            seg_id = int(str(raw_id).strip())
        except (TypeError, ValueError):
            continue
        mapped[seg_id] = cleaned_vi

    if not mapped and expected_ids and len(positional_texts) == len(expected_ids):
        for seg_id, txt in zip(expected_ids, positional_texts):
            mapped[seg_id] = txt

    glossary: dict[str, str] = {}
    for k, v in glossary_raw.items():
        if isinstance(k, str) and isinstance(v, str):
            ck, cv = k.strip(), re.sub(r'\s+', ' ', v).strip()
            if ck and cv and len(ck) <= 40 and len(cv) <= 60:
                glossary[ck] = cv
    return mapped, glossary


_RETRY_DURATION_RE = re.compile(
    r'(?:retry\s+in|retrydelay["\s:=]+)\s*'
    r'(?:(\d+(?:\.\d+)?)h)?(?:(\d+(?:\.\d+)?)m(?!s))?(?:(\d+(?:\.\d+)?)s|(\d+(?:\.\d+)?)ms)?',
    re.IGNORECASE,
)


def _parse_retry_after_seconds(detail: str, header_value: str | None = None) -> float | None:
    if header_value:
        try:
            val = float(header_value.strip())
            if math.isfinite(val) and val >= 0:
                return val
        except ValueError:
            pass
    m = _RETRY_DURATION_RE.search(detail or '')
    if m and any(m.groups()):
        hours = float(m.group(1) or 0)
        mins = float(m.group(2) or 0)
        secs = float(m.group(3) or 0)
        ms = float(m.group(4) or 0)
        total = hours * 3600.0 + mins * 60.0 + secs + ms / 1000.0
        if math.isfinite(total) and total > 0:
            return total
    return None


def _is_daily_quota_error(detail: str, retry_seconds: float | None = None) -> bool:
    if retry_seconds is not None and retry_seconds > 60.0:
        return True
    lower = (detail or '').lower()
    if any(tok in lower for tok in (
        'perday', 'per_day', 'requests per day', 'tokens per day',
        'limit: 0', 'daily', ' rpd', '(rpd', ' tpd', '(tpd',
    )):
        return True
    return ('quota' in lower or 'limit' in lower) and 'day' in lower


def _extract_http_error_detail(exc: HTTPError) -> str:
    try:
        body = exc.read().decode('utf-8', errors='replace')
    except Exception:
        return ''
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict):
            err = parsed.get('error')
            if isinstance(err, dict) and isinstance(err.get('message'), str):
                return err['message'].strip()
            if isinstance(err, str):
                return err.strip()
            if isinstance(parsed.get('message'), str):
                return parsed['message'].strip()
    except ValueError:
        pass
    return body.strip()[:400]


class _HttpStatusError(RuntimeError):
    def __init__(
        self,
        code: int,
        message: str,
        *,
        daily_quota: bool = False,
        retry_after: float | None = None,
        detail: str = '',
    ):
        super().__init__(message)
        self.code = code
        self.daily_quota = daily_quota
        self.retry_after = retry_after
        self.detail = detail


class _ContentBlockedError(RuntimeError):
    pass


class _TruncatedResponseError(RuntimeError):
    pass


def _http_post_json(
    url: str,
    payload: dict,
    headers: dict[str, str],
    stop: Event,
    *,
    timeout: int = 90,
    max_retries: int = 3,
    log: Callable[[str], None] | None = None,
) -> dict:
    body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req_headers = {
        'Content-Type': 'application/json; charset=utf-8',
        'Accept': 'application/json',
        'User-Agent': 'DoRaStudio/2.1',
        **headers,
    }
    for attempt in range(max_retries + 1):
        if stop.is_set():
            raise Cancelled('Đã yêu cầu dừng.')
        req = Request(url, data=body, headers=req_headers, method='POST')
        try:
            with urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode('utf-8', errors='replace').lstrip('\ufeff')
            return json.loads(raw)
        except HTTPError as exc:
            code = exc.code
            detail = _extract_http_error_detail(exc)
            retry_header = exc.headers.get('Retry-After') if exc.headers else None
            retry_secs = _parse_retry_after_seconds(detail, retry_header)
            daily_quota = (code == 429 and _is_daily_quota_error(detail, retry_secs))

            if code == 429 and daily_quota:
                raise _HttpStatusError(
                    code,
                    f'Model đã hết hạn mức miễn phí trong ngày (HTTP 429). {detail}'.strip(),
                    daily_quota=True,
                    retry_after=retry_secs,
                    detail=detail,
                ) from exc

            if code in (429, 500, 502, 503, 504) and attempt < max_retries:
                if retry_secs is not None and retry_secs <= 45.0:
                    delay = max(1.0, min(45.0, retry_secs + 1.0))
                else:
                    delay = float(min(30, 3 * (2 ** attempt)))
                if log:
                    log(f'AI dịch tạm bận (HTTP {code}), tự thử lại sau {int(round(delay))}s…')
                if stop.wait(delay):
                    raise Cancelled('Đã yêu cầu dừng.')
                continue
            if code in (401, 403):
                raise _HttpStatusError(
                    code,
                    f'API key không hợp lệ hoặc bị từ chối quyền truy cập (HTTP {code}). '
                    f'Kiểm tra lại API key. {detail}'.strip(),
                    detail=detail,
                ) from exc
            if code == 429:
                raise _HttpStatusError(
                    code,
                    f'Đã chạm giới hạn lượt gọi miễn phí (HTTP 429). Đợi ~1 phút rồi thử lại hoặc đổi sang Groq / Ollama. {detail}'.strip(),
                    daily_quota=daily_quota,
                    retry_after=retry_secs,
                    detail=detail,
                ) from exc
            raise _HttpStatusError(code, f'Lỗi HTTP {code}: {detail or exc.reason}', detail=detail) from exc
        except (URLError, TimeoutError, OSError, HTTPException) as exc:
            if attempt < max_retries:
                delay = float(2 * (attempt + 1))
                if log:
                    log(f'Lỗi mạng tạm thời ({exc}), thử lại sau {int(delay)}s…')
                if stop.wait(delay):
                    raise Cancelled('Đã yêu cầu dừng.')
                continue
            raise RuntimeError(f'Không kết nối được máy chủ dịch AI: {exc}') from exc
        except ValueError as exc:
            if attempt < max_retries:
                delay = float(2 * (attempt + 1))
                if log:
                    log(f'Phản hồi máy chủ AI bị cắt ngang ({exc}), thử lại sau {int(delay)}s…')
                if stop.wait(delay):
                    raise Cancelled('Đã yêu cầu dừng.')
                continue
            raise RuntimeError(f'Máy chủ dịch AI trả về dữ liệu không phải JSON: {exc}') from exc
    raise RuntimeError('Không nhận được phản hồi từ máy chủ dịch AI.')


_GEMINI_SAFETY_SETTINGS = [
    {'category': 'HARM_CATEGORY_HARASSMENT', 'threshold': 'BLOCK_NONE'},
    {'category': 'HARM_CATEGORY_HATE_SPEECH', 'threshold': 'BLOCK_NONE'},
    {'category': 'HARM_CATEGORY_SEXUALLY_EXPLICIT', 'threshold': 'BLOCK_NONE'},
    {'category': 'HARM_CATEGORY_DANGEROUS_CONTENT', 'threshold': 'BLOCK_NONE'},
    {'category': 'HARM_CATEGORY_CIVIC_INTEGRITY', 'threshold': 'BLOCK_NONE'},
]


def _gemini_generation_config(model: str, *, thinking_level: str | None = None) -> dict:
    cfg: dict = {
        'responseMimeType': 'application/json',
        'maxOutputTokens': 12288,
    }
    lower = model.lower()
    if any(tag in lower for tag in ('gemini-3', 'gemini-4', 'helium')):
        # Gemini 3.x/4.x warn that custom low temperature can cause looping/timeouts,
        # and default to medium/high thinking unless thinkingLevel is lowered.
        level = thinking_level or ('minimal' if 'flash-lite' in lower else 'low')
        cfg['thinkingConfig'] = {'thinkingLevel': level}
    else:
        cfg['temperature'] = 0.25
    return cfg


def format_ytdlp_error(raw_output: str, *, has_cookies: bool = False) -> str:
    """Turn verbose yt-dlp stderr into a clear, actionable Vietnamese message."""
    text = str(raw_output or '').strip()
    low = text.lower()
    if (
        'confirm you\'re not a bot' in low
        or 'confirm you’re not a bot' in low
        or 'sign in to confirm' in low
        or 'use --cookies-from-browser or --cookies' in low
    ):
        if has_cookies:
            return (
                'YouTube từ chối tệp cookies.txt hiện tại (cookies đã hết hạn hoặc chưa đăng nhập YouTube). '
                'Hãy xuất lại cookies.txt mới từ trình duyệt đã đăng nhập YouTube trong mục "Kho Video & Hệ thống → Tệp Cookies yt-dlp", '
                'hoặc tải video về máy rồi chọn file trực tiếp.'
            )
        return (
            'YouTube đang yêu cầu xác minh đăng nhập với địa chỉ mạng này nên không thể tải tự động. '
            'Cách xử lý nhanh: (1) Xuất file cookies.txt từ trình duyệt đang đăng nhập YouTube rồi chọn tại '
            '"Kho Video & Hệ thống → Tệp Cookies yt-dlp"; hoặc (2) Tải video về máy rồi bấm chọn File trực tiếp.'
        )
    if 'video unavailable' in low or 'private video' in low or 'members-only' in low:
        return 'Video YouTube này đang ở chế độ riêng tư, hội viên hoặc không khả dụng ở khu vực hiện tại.'
    if 'http error 403' in low:
        return (
            'Máy chủ video từ chối tải (HTTP 403). Hãy thử lại sau vài giây, tắt VPN/Proxy nếu đang bật, '
            'hoặc nạp file cookies.txt trong mục "Kho Video & Hệ thống".'
        )
    # Keep only the most relevant ERROR lines instead of dumping 20 raw yt-dlp progress lines.
    err_lines = [ln.strip() for ln in text.splitlines() if ln.strip().startswith('ERROR:')]
    if err_lines:
        return ' '.join(err_lines[-2:])[:420]
    return text[-420:] if len(text) > 420 else text


def _call_gemini(
    system_prompt: str,
    user_prompt: str,
    model: str,
    api_key: str,
    stop: Event,
    log: Callable[[str], None] | None = None,
    *,
    timeout: int = 75,
    max_retries: int = 2,
    exhausted: set[str] | None = None,
    images: list[tuple[int, bytes]] | None = None,
    file_uris: list[str] | None = None,
    thinking_level: str | None = None,
) -> tuple[str, str]:
    key = api_key.strip()
    if not key:
        raise RuntimeError('Chưa nhập Gemini API Key. Lấy key miễn phí tại aistudio.google.com/apikey rồi dán vào ứng dụng.')
    if key.startswith('gsk_'):
        raise RuntimeError('Key bắt đầu bằng "gsk_" là API Key của Groq, không phải Gemini. Hãy chuyển sang tab "Groq / OpenAI" rồi dán key vào đó.')
    requested = (model or PROVIDER_DEFAULTS['gemini']['model']).strip()
    all_candidates = [requested] + [m for m in GEMINI_FREE_FALLBACKS if m != requested]
    candidates = [m for m in all_candidates if not (exhausted and m in exhausted)]
    if not candidates:
        raise RuntimeError(
            'Tất cả model Gemini miễn phí trên tài khoản này đều đã chạm hạn mức hôm nay. '
            'Hãy đổi sang tab "Groq / OpenAI" (miễn phí tại console.groq.com), "Ollama Local", hoặc "MarianMT (Cũ)".'
        )
    file_parts: list[dict] = [{'fileData': {'fileUri': u}} for u in (file_uris or []) if str(u or '').strip()]
    user_parts: list[dict] = [*file_parts, {'text': user_prompt}]
    if images:
        for seg_id, jpg_bytes in images:
            if not jpg_bytes:
                continue
            user_parts.append({'text': f'[Khung hình câu #{seg_id}]'})
            user_parts.append({
                'inlineData': {
                    'mimeType': 'image/jpeg',
                    'data': base64.b64encode(jpg_bytes).decode('ascii'),
                }
            })
    last_err: Exception | None = None
    timeout_fallbacks = 0
    for idx, candidate in enumerate(candidates):
        url = f'https://generativelanguage.googleapis.com/v1beta/models/{candidate}:generateContent'
        payload = {
            'systemInstruction': {'parts': [{'text': system_prompt}]},
            'contents': [{'role': 'user', 'parts': user_parts}],
            'generationConfig': _gemini_generation_config(candidate, thinking_level=thinking_level),
            'safetySettings': _GEMINI_SAFETY_SETTINGS,
        }
        try:
            data = _http_post_json(
                url, payload, {'x-goog-api-key': key}, stop,
                timeout=timeout, max_retries=max_retries, log=log,
            )
        except _HttpStatusError as exc:
            detail_lower = (exc.detail or str(exc)).lower()
            if exc.code in (401, 403):
                raise RuntimeError(f'Gemini API: {exc}') from exc
            if exc.code == 400:
                if 'api key' in detail_lower or 'api_key' in detail_lower:
                    raise RuntimeError(
                        'Gemini API Key không hợp lệ. Hãy kiểm tra hoặc tạo key mới tại aistudio.google.com/apikey.'
                    ) from exc
                if 'location is not supported' in detail_lower or 'not available in your country' in detail_lower:
                    raise RuntimeError(
                        'Khu vực mạng / VPN hiện tại không được Google Gemini API hỗ trợ. '
                        'Hãy tắt VPN hoặc chuyển sang tab "Groq / OpenAI".'
                    ) from exc
                # Retry once with minimal config (still preserving file_parts if provided so YouTube video isn't dropped).
                minimal_payload = {
                    'systemInstruction': {'parts': [{'text': system_prompt}]},
                    'contents': [{'role': 'user', 'parts': [*file_parts, {'text': user_prompt}]}],
                    'generationConfig': {'responseMimeType': 'application/json'},
                }
                try:
                    data = _http_post_json(
                        url, minimal_payload, {'x-goog-api-key': key}, stop,
                        timeout=timeout, max_retries=0, log=log,
                    )
                except _HttpStatusError as exc2:
                    if idx + 1 < len(candidates):
                        last_err = exc2
                        if log:
                            log(f'Gemini "{candidate}" không tương thích tham số (HTTP 400), chuyển sang "{candidates[idx + 1]}"…')
                        continue
                    raise RuntimeError(f'Gemini API: {exc2}') from exc2
            elif exc.code in (404, 429, 500, 502, 503, 504):
                if exhausted is not None and (exc.code == 404 or exc.daily_quota):
                    exhausted.add(candidate)
                if idx + 1 < len(candidates):
                    last_err = exc
                    reason = (
                        'hết hạn mức hôm nay (429)' if exc.daily_quota
                        else f'tạm giới hạn/bận (HTTP {exc.code})'
                    )
                    if log:
                        log(f'Gemini "{candidate}" {reason}, tự chuyển sang "{candidates[idx + 1]}"…')
                    continue
                if exc.code == 429:
                    raise RuntimeError(
                        'Tất cả model Gemini miễn phí đều đã hết hạn mức (HTTP 429). '
                        'Đợi qua lượt giới hạn hoặc chuyển sang tab "Groq / OpenAI" (miễn phí, hạn mức cao), '
                        '"Ollama Local" hoặc "MarianMT (Cũ)".'
                    ) from exc
                raise RuntimeError(f'Gemini API: {exc}') from exc
            else:
                raise RuntimeError(f'Gemini API: {exc}') from exc
        except RuntimeError as exc:
            if ('timed out' in str(exc).lower() or 'không kết nối' in str(exc).lower()) and timeout_fallbacks < 2 and idx + 1 < len(candidates):
                timeout_fallbacks += 1
                last_err = exc
                if log:
                    log(f'Gemini "{candidate}" phản hồi chậm/gián đoạn, thử sang "{candidates[idx + 1]}"…')
                continue
            raise RuntimeError(
                f'{exc}. Kiểm tra mạng / VPN / Proxy hoặc thử đổi sang tab Groq / OpenAI.'
            ) from exc

        cands = data.get('candidates') or []
        first = (cands[0] if cands else {}) or {}
        finish_reason = str(first.get('finishReason') or '').upper()
        parts = ((first.get('content') or {}).get('parts') or [])
        text = ''.join(p.get('text', '') for p in parts if isinstance(p, dict)).strip()
        if not text:
            block = ((data.get('promptFeedback') or {}).get('blockReason') or finish_reason or '')
            if block in ('SAFETY', 'RECITATION', 'PROHIBITED_CONTENT', 'BLOCKLIST', 'SPII', 'OTHER'):
                raise _ContentBlockedError(f'Gemini chặn đoạn thoại theo bộ lọc nội dung ({block}).')
            if idx + 1 < len(candidates):
                last_err = RuntimeError(f'Gemini "{candidate}" trả về rỗng ({block or "empty"}).')
                if log:
                    log(f'Gemini "{candidate}" trả về rỗng, thử sang "{candidates[idx + 1]}"…')
                continue
            raise RuntimeError(f'Gemini không trả về nội dung dịch{f" ({block})" if block else ""}.')
        if finish_reason == 'MAX_TOKENS' and _loads_lenient_json(_extract_json_text(text)) is None:
            raise _TruncatedResponseError('Phản hồi Gemini bị cắt do vượt giới hạn token.')
        return text, candidate
    raise RuntimeError(
        f'Gemini API: tất cả model miễn phí đều tạm không khả dụng ({last_err}). '
        'Hãy thử chuyển sang tab "Groq / OpenAI", "Ollama Local" hoặc "MarianMT (Cũ)".'
    )


def _normalize_http_base_url(base_url: str, default_url: str) -> str:
    cleaned = (base_url or default_url).strip().strip('"').strip("'").rstrip('/')
    if not cleaned:
        cleaned = default_url
    if '://' not in cleaned:
        scheme = 'http://' if cleaned.startswith(('localhost', '127.0.0.1', '0.0.0.0')) else 'https://'
        cleaned = scheme + cleaned
    return cleaned


def _openai_chat_url(base_url: str) -> str:
    cleaned = _normalize_http_base_url(base_url, PROVIDER_DEFAULTS['openai']['base_url'])
    if cleaned.endswith('/chat/completions'):
        return cleaned
    return f'{cleaned}/chat/completions'


def _call_openai_compat(
    system_prompt: str,
    user_prompt: str,
    model: str,
    base_url: str,
    api_key: str,
    stop: Event,
    log: Callable[[str], None] | None = None,
    *,
    timeout: int = 60,
    max_retries: int = 2,
    exhausted: set[str] | None = None,
) -> tuple[str, str]:
    key = api_key.strip()
    if not key:
        raise RuntimeError('Chưa nhập API Key cho Groq / OpenAI-compatible. Lấy key miễn phí tại console.groq.com hoặc openrouter.ai.')
    if key.startswith('AIza'):
        raise RuntimeError('Key bắt đầu bằng "AIza" là API Key của Gemini. Hãy chuyển sang tab "Gemini (Free)" rồi dán key vào đó.')
    chosen_model = (model or PROVIDER_DEFAULTS['openai']['model']).strip()
    url = _openai_chat_url(base_url)
    is_groq = 'api.groq.com' in url.lower()
    headers = {'Authorization': f'Bearer {key}'}
    if 'openrouter.ai' in url.lower():
        headers['HTTP-Referer'] = 'https://github.com/trantuanan2004tq-debug/videoAI'
        headers['X-Title'] = 'DoRa Studio'

    if is_groq:
        all_candidates = [chosen_model] + [m for m in GROQ_FREE_FALLBACKS if m != chosen_model]
        candidates = [m for m in all_candidates if not (exhausted and m in exhausted)] or all_candidates
    else:
        candidates = [chosen_model]

    last_err: Exception | None = None
    for idx, candidate in enumerate(candidates):
        payload: dict = {
            'model': candidate,
            'temperature': 0.25,
            'messages': [
                {'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': user_prompt},
            ],
        }
        try:
            data = _http_post_json(
                url, payload, headers, stop,
                timeout=timeout, max_retries=max_retries, log=log,
            )
        except _HttpStatusError as exc:
            detail_lower = (exc.detail or str(exc)).lower()
            if exc.code in (401, 403):
                raise RuntimeError(f'OpenAI/Groq API: {exc}') from exc
            if exc.code == 400 and any(tok in detail_lower for tok in ('temperature', 'response_format', 'json_validate_failed')):
                # Some reasoning models reject temperature or strict JSON mode; retry cleanly without them.
                bare_payload = {'model': candidate, 'messages': payload['messages']}
                try:
                    data = _http_post_json(url, bare_payload, headers, stop, timeout=timeout, max_retries=0, log=log)
                except _HttpStatusError as exc2:
                    if idx + 1 < len(candidates):
                        last_err = exc2
                        if log:
                            log(f'Groq "{candidate}" lỗi tham số, tự chuyển sang "{candidates[idx + 1]}"…')
                        continue
                    raise RuntimeError(f'OpenAI/Groq API: {exc2}') from exc2
            elif is_groq and (
                exc.code in (404, 429, 500, 502, 503, 504)
                or (exc.code == 400 and any(tok in detail_lower for tok in ('decommissioned', 'not found', 'does not exist', 'model_not_found')))
            ):
                if exhausted is not None and (exc.code in (400, 404) or exc.daily_quota):
                    exhausted.add(candidate)
                if idx + 1 < len(candidates):
                    last_err = exc
                    if log:
                        log(f'Groq "{candidate}" không khả dụng/hết hạn mức (HTTP {exc.code}), tự chuyển sang "{candidates[idx + 1]}"…')
                    continue
                raise RuntimeError(f'OpenAI/Groq API: {exc}') from exc
            else:
                raise RuntimeError(f'OpenAI/Groq API: {exc}') from exc
        except RuntimeError as exc:
            if is_groq and idx + 1 < len(candidates):
                last_err = exc
                if log:
                    log(f'Groq "{candidate}" gián đoạn, thử sang "{candidates[idx + 1]}"…')
                continue
            raise

        choices = data.get('choices') or []
        first = (choices[0] if choices else {}) or {}
        finish_reason = str(first.get('finish_reason') or '').lower()
        message = first.get('message') or {}
        content = message.get('content')
        if isinstance(content, list):
            content = ''.join(part.get('text', '') for part in content if isinstance(part, dict))
        text = (content or '').strip()
        if not text:
            if finish_reason == 'content_filter':
                raise _ContentBlockedError('API lọc nội dung đoạn thoại này.')
            if idx + 1 < len(candidates):
                last_err = RuntimeError(f'Model "{candidate}" trả về rỗng.')
                continue
            raise RuntimeError('API tương thích OpenAI không trả về nội dung dịch.')
        if finish_reason == 'length' and _loads_lenient_json(_extract_json_text(text)) is None:
            raise _TruncatedResponseError('Phản hồi API bị cắt do vượt giới hạn token.')
        return text, candidate
    raise RuntimeError(f'OpenAI/Groq API: không có model khả dụng ({last_err}).')


def _call_ollama(
    system_prompt: str,
    user_prompt: str,
    model: str,
    base_url: str,
    stop: Event,
    log: Callable[[str], None] | None = None,
    *,
    timeout: int = 180,
    max_retries: int = 1,
) -> tuple[str, str]:
    chosen_model = (model or PROVIDER_DEFAULTS['ollama']['model']).strip()
    root_url = _normalize_http_base_url(base_url, PROVIDER_DEFAULTS['ollama']['base_url'])
    url = root_url if root_url.endswith('/api/chat') else f'{root_url}/api/chat'
    payload = {
        'model': chosen_model,
        'stream': False,
        'format': 'json',
        'options': {'temperature': 0.25, 'num_predict': 4096},
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
    }
    try:
        data = _http_post_json(url, payload, {}, stop, timeout=timeout, max_retries=max_retries, log=log)
    except _HttpStatusError as exc:
        if exc.code == 404:
            raise RuntimeError(
                f'Ollama chưa có model "{chosen_model}". Mở Terminal/CMD và chạy: ollama pull {chosen_model}'
            ) from exc
        raise RuntimeError(f'Ollama: {exc}') from exc
    except RuntimeError as exc:
        raise RuntimeError(
            f'Không kết nối được Ollama tại {root_url}. Hãy mở ứng dụng Ollama và chạy "ollama pull {chosen_model}". Chi tiết: {exc}'
        ) from exc
    text = ((data.get('message') or {}).get('content') or '').strip()
    if not text:
        # Some local reasoning models output empty content when format="json" is forced; retry without it.
        fallback_payload = dict(payload)
        fallback_payload.pop('format', None)
        data = _http_post_json(url, fallback_payload, {}, stop, timeout=timeout, max_retries=0, log=log)
        text = ((data.get('message') or {}).get('content') or '').strip()
    if not text:
        raise RuntimeError('Ollama không trả về nội dung dịch.')
    return text, chosen_model


def test_translator_connection(
    provider: str,
    *,
    model: str = '',
    base_url: str = '',
    api_key: str = '',
    style: str = 'movie',
) -> str:
    """Verify translator connectivity with a tiny 1-line sample and return a user-friendly status."""
    if provider == 'marian':
        folder = _marian_model_dir(model or PROVIDER_DEFAULTS['marian']['model'], lambda _: None)
        return f'MarianMT offline sẵn sàng tại:\n{folder}'
    sample = [(1, Segment(0.0, 2.2, '你好，今天天气真好！'))]
    sys_p, usr_p = _build_translation_prompt(sample, style, [], {})
    stop = Event()
    requested = (model or PROVIDER_DEFAULTS.get(provider, {}).get('model', '')).strip()
    if provider == 'gemini':
        raw, used_model = _call_gemini(sys_p, usr_p, model, api_key, stop, timeout=20, max_retries=0)
    elif provider == 'openai':
        raw, used_model = _call_openai_compat(sys_p, usr_p, model, base_url, api_key, stop, timeout=20, max_retries=0)
    elif provider == 'ollama':
        raw, used_model = _call_ollama(sys_p, usr_p, model, base_url, stop, timeout=45, max_retries=0)
    else:
        raise ValueError(f'Bộ dịch không hợp lệ: {provider}')
    mapped, _ = _parse_translation_json(raw, expected_ids=[1])
    translated = mapped.get(1, '').strip()
    if not translated:
        raise RuntimeError('Kết nối được nhưng AI không trả về câu dịch mẫu hợp lệ.')
    note = ''
    if requested and used_model != requested:
        note = f'\n(Model "{requested}" tạm hết hạn mức nên app đã tự chuyển dự phòng sang "{used_model}"!)'
    return f'Kết nối thành công ({used_model})!{note}\nDịch thử: "你好，今天天气真好！" → "{translated}"'


class Pipeline:
    def __init__(self, config: Config, log: Callable[[str], None], progress: Callable[[float], None],
                 stop: Event, *, stage: Callable[[str], None] | None = None):
        model_environment()
        self.cfg, self.log, self.progress, self.stop = config, log, progress, stop
        self.stage = stage or log
        self.ffmpeg = tool('ffmpeg')
        self.ffprobe = tool('ffprobe')
        self.work = self.dest = None
        self.env = _strip_secret_env(dict(os.environ))  # do not pass API credentials to subprocesses
        self.env['PATH'] = str(Path(self.ffmpeg).parent) + os.pathsep + self.env.get('PATH', '')
        self.env['PYTHONIOENCODING'] = 'utf-8'
        self.env['PYTHONUTF8'] = '1'

    def check(self):
        if self.stop.is_set():
            raise Cancelled('Đã yêu cầu dừng.')

    def run_command(self, args: list, cwd: Path | None = None):
        self.check()
        logfile = self.work / 'process.log'
        with logfile.open('ab') as f:
            p = subprocess.Popen([str(x) for x in args], cwd=cwd, env=self.env,
                                 stdin=subprocess.DEVNULL, stdout=f, stderr=subprocess.STDOUT,
                                 creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            try:
                while p.poll() is None:
                    if self.stop.wait(0.2):
                        p.terminate()
                        try:
                            p.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            p.kill()
                            p.wait()
                        raise Cancelled('Đã dừng tiến trình.')
            finally:
                if p.poll() is None:
                    p.kill()
                    p.wait()
        if p.returncode:
            with logfile.open('rb') as f:
                f.seek(max(0, logfile.stat().st_size - 4500))
                tail = f.read().decode('utf-8', errors='replace')
            raise RuntimeError(f'{Path(str(args[0])).name} lỗi (mã {p.returncode}):\n{tail}')

    def ff(self, *args, cwd=None):
        self.run_command([self.ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', *args], cwd)

    def probe(self, path: Path) -> dict:
        self.check()
        p = subprocess.run([self.ffprobe, '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(path)],
                           capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=60,
                           creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), env=self.env)
        if p.returncode:
            raise RuntimeError(f'Không đọc được media: {p.stderr}')
        return json.loads(p.stdout)

    def _read_video_title(self, source_path: Path) -> str:
        if self.work:
            info_json = self.work / 'source.info.json'
            if info_json.is_file():
                try:
                    meta = json.loads(info_json.read_text(encoding='utf-8'))
                    if isinstance(meta, dict) and isinstance(meta.get('title'), str) and meta['title'].strip():
                        return re.sub(r'\s+', ' ', meta['title']).strip()[:240]
                except (OSError, ValueError):
                    pass
        stem = source_path.stem.strip()
        if stem and stem.lower() != 'source':
            return stem[:240]
        return ''

    def acquire(self) -> Path:
        source = extract_source(self.cfg.source)
        if urlparse(source).scheme in ('http', 'https'):
            self.stage('yt-dlp · Tải video')
            args = [
                python_cli(), '-m', 'yt_dlp', '--ignore-config', '--no-playlist', '--no-mtime',
                '--write-info-json', '--match-filters', '!is_live', '--socket-timeout', '30', '--retries', '5',
                '--fragment-retries', '5', '--newline', '--progress-delta', '5',
                '--ffmpeg-location', str(Path(self.ffmpeg).parent),
                '-f', 'bv*[height<=1920]+ba/b[height<=1920]/b', '--merge-output-format', 'mp4',
            ]
            for runtime in ('deno', 'node'):
                runtime_path = optional_tool(runtime)
                if runtime_path:
                    args.extend(['--js-runtimes', f'{runtime}:{runtime_path}'])
                    break
            if self.cfg.cookies_file:
                cookies = Path(self.cfg.cookies_file).expanduser().resolve()
                if not cookies.is_file():
                    raise RuntimeError(f'File cookies không tồn tại: {cookies}')
                args.extend(['--cookies', str(cookies)])
            args.extend(['-o', str(self.work / 'source.%(ext)s'), '--', source])
            try:
                self.run_command(args)
            except RuntimeError as exc:
                msg = format_ytdlp_error(str(exc), has_cookies=bool(self.cfg.cookies_file))
                raise RuntimeError(msg) from exc
            candidates = [p for p in self.work.glob('source.*') if p.suffix.lower() in {'.mp4','.webm','.mkv','.mov','.flv','.m4v','.avi','.ts'}]
            if len(candidates) != 1:
                raise RuntimeError('Cần một video tải hoàn chỉnh. Không hỗ trợ phát trực tiếp. Bạn có thể chọn tệp video trên máy.')
            return candidates[0]
        path = Path(source).expanduser().resolve()
        if not path.is_file():
            raise RuntimeError('File video không tồn tại.')
        return path

    def transcribe(self, audio: Path, duration: float) -> list[Segment]:
        self.stage(f'Whisper {self.cfg.whisper} · Kiểm tra mô hình')
        from faster_whisper import WhisperModel
        model_dir = _whisper_model_dir(self.cfg.whisper, self.log, self.stage)
        self.check()
        threads = _whisper_cpu_threads()
        beam = 1 if self.cfg.whisper in ('tiny', 'base') else 2
        self.stage(f'Whisper {self.cfg.whisper} · Nạp mô hình ({threads} luồng CPU)')
        try:
            model = WhisperModel(
                _ct2_model_path(model_dir), device='cpu', compute_type='int8',
                cpu_threads=threads, local_files_only=True,
            )
        except (OSError, RuntimeError, ValueError) as exc:
            if Path(self.cfg.whisper).is_dir() or os.environ.get('HF_HUB_OFFLINE', '').lower() in ('1', 'true', 'yes'):
                raise RuntimeError(
                    f'Whisper không nạp được mô hình từ {model_dir}. '
                    f'Kiểm tra tính toàn vẹn của model.bin và Windows Defender. Chi tiết: {exc}'
                ) from exc
            self.log(f'Whisper {self.cfg.whisper}: tệp mô hình trong cache lỗi ({exc}); đang tải lại sạch…')
            model_dir = _whisper_model_dir(self.cfg.whisper, self.log, self.stage, force=True)
            self.check()
            self.stage(f'Whisper {self.cfg.whisper} · Nạp mô hình ({threads} luồng CPU)')
            try:
                model = WhisperModel(
                    _ct2_model_path(model_dir), device='cpu', compute_type='int8',
                    cpu_threads=threads, local_files_only=True,
                )
            except (OSError, RuntimeError, ValueError) as retry_exc:
                raise RuntimeError(
                    f'Whisper vẫn không mở được mô hình tại {model_dir} sau khi tải lại. '
                    f'Kiểm tra Windows Defender / antivirus hoặc dung lượng ổ đĩa. Chi tiết: {retry_exc}'
                ) from retry_exc
        self.check()
        self.stage(f'Whisper · Nhận diện tiếng Trung ({threads} luồng, beam={beam})')
        segments, _ = model.transcribe(
            str(audio), language='zh', task='transcribe',
            vad_filter=True, beam_size=beam, condition_on_previous_text=False,
            initial_prompt=WHISPER_ZH_PROMPT,
        )
        rows = []
        for s in segments:
            self.check()
            rows.append(Segment(s.start, s.end, s.text))
            self.progress(15 + 25 * min(1, s.end / duration))
        rows = normalize_segments(rows, duration)
        if not rows:
            raise RuntimeError('Không nhận diện được lời thoại tiếng Trung.')
        self.log(f'Nhận diện {len(rows)} đoạn.')
        return rows

    def translate(self, rows: list[Segment]):
        provider = (self.cfg.translator or 'marian').strip().lower()
        if provider in ('gemini', 'openai', 'ollama'):
            self._translate_llm(rows, provider)
            return
        if provider != 'marian':
            raise RuntimeError(f'Bộ dịch không được hỗ trợ: {provider}')
        self._translate_marian(rows)

    def _translate_llm(self, rows: list[Segment], provider: str):
        label = TRANSLATOR_LABELS.get(provider, provider)
        style_key = self.cfg.translator_style if self.cfg.translator_style in TRANSLATION_STYLES else 'movie'
        style_name = TRANSLATION_STYLES[style_key][0]
        active_model = (self.cfg.translator_model or PROVIDER_DEFAULTS[provider]['model']).strip()
        base_url = (self.cfg.translator_base_url or PROVIDER_DEFAULTS[provider]['base_url']).strip()
        api_key = (self.cfg.translator_api_key or '').strip()
        user_context = (self.cfg.translator_context or '').strip()
        series_name = (self.cfg.translator_series or '').strip()
        exhausted_models: set[str] = set()

        media_meta: dict = {}
        if self.work and (self.work / 'media.json').is_file():
            try:
                loaded_meta = json.loads((self.work / 'media.json').read_text(encoding='utf-8'))
                if isinstance(loaded_meta, dict):
                    media_meta = loaded_meta
            except (OSError, ValueError):
                media_meta = {}
        video_title = str(media_meta.get('title') or '').strip()
        video_source = str(media_meta.get('source') or '').strip()

        self.stage(f'{label} · Chuẩn bị dịch ngữ cảnh ({style_name})')
        series_note = f' · Bộ phim: {series_name}' if series_name else ''
        self.log(f'Bộ dịch AI: {label} ({active_model}) · Phong cách: {style_name}{series_note}.')

        def invoke_llm(
            sys_p: str,
            usr_p: str,
            *,
            images: list[tuple[int, bytes]] | None = None,
            thinking_level: str | None = None,
        ) -> str:
            nonlocal active_model
            if provider == 'gemini':
                extra: dict = {'exhausted': exhausted_models}
                if images:
                    extra['images'] = images
                if thinking_level:
                    extra['thinking_level'] = thinking_level
                raw, used = _call_gemini(
                    sys_p, usr_p, active_model, api_key, self.stop, self.log, **extra,
                )
            elif provider == 'openai':
                raw, used = _call_openai_compat(
                    sys_p, usr_p, active_model, base_url, api_key, self.stop, self.log,
                    exhausted=exhausted_models,
                )
            else:
                raw, used = _call_ollama(sys_p, usr_p, active_model, base_url, self.stop, self.log)
            active_model = used
            return raw

        series_mem = load_series_memory(series_name) if series_name else {}
        glossary: dict[str, str] = dict(series_mem.get('glossary') or {})
        script_bible: dict = {}
        if series_mem:
            for field in ('summary', 'characters', 'pronoun_rules'):
                if series_mem.get(field):
                    script_bible[field] = series_mem[field]
            self.log(
                f'Đã nạp bộ nhớ bộ phim "{series_mem["name"]}": '
                f'{len(series_mem.get("characters") or [])} nhân vật, '
                f'{len(series_mem.get("pronoun_rules") or [])} quy tắc xưng hô, '
                f'{len(glossary)} thuật ngữ.'
            )

        # Stage 1: Whole-script analysis (+ per-segment keyframes on Gemini Vision) for videos >= 4 lines.
        total = len(rows)
        if total >= 4:
            self.check()
            frames: list[tuple[int, bytes]] = []
            if provider == 'gemini' and self.cfg.translator_vision and video_source and self.work:
                self.stage(f'{label} · Trích khung hình câu thoại cho AI phân tích')
                frames = _extract_segment_keyframes(
                    self.ffmpeg, self.env, video_source, rows, self.work,
                    stop=self.stop, log=self.log,
                )
            elif provider != 'gemini' and self.cfg.translator_vision:
                self.log(f'{label}: phân tích kịch bản toàn bài bằng văn bản (xem ảnh khung hình chỉ hỗ trợ trên Gemini).')
            self.stage(f'{label} · Phân tích toàn bộ kịch bản & quy ước xưng hô')
            a_sys, a_usr = _build_analysis_prompt(
                rows, style_key, title=video_title, user_context=user_context,
                series_memory=series_mem, frame_ids=[sid for sid, _ in frames],
            )
            try:
                raw_bible = invoke_llm(
                    a_sys, a_usr,
                    images=frames or None,
                    thinking_level='low' if provider == 'gemini' else None,
                )
                parsed_bible = _parse_script_bible(raw_bible)
                if parsed_bible:
                    if parsed_bible.get('glossary'):
                        for k, v in parsed_bible['glossary'].items():
                            if k not in glossary:
                                glossary[k] = v
                    # Merge newly discovered characters & pronoun rules while preserving series memory first.
                    if parsed_bible.get('summary'):
                        script_bible['summary'] = parsed_bible['summary']
                    if parsed_bible.get('genre'):
                        script_bible['genre'] = parsed_bible['genre']
                    if parsed_bible.get('characters'):
                        existing_names = {str(c.get('name', '')).casefold() for c in script_bible.get('characters') or []}
                        merged_chars = list(script_bible.get('characters') or [])
                        for ch in parsed_bible['characters']:
                            if str(ch.get('name', '')).casefold() not in existing_names:
                                merged_chars.append(ch)
                                existing_names.add(str(ch.get('name', '')).casefold())
                        script_bible['characters'] = merged_chars[:30]
                    if parsed_bible.get('pronoun_rules'):
                        seen_r = {r.casefold() for r in script_bible.get('pronoun_rules') or []}
                        merged_r = list(script_bible.get('pronoun_rules') or [])
                        for r in parsed_bible['pronoun_rules']:
                            if r.casefold() not in seen_r:
                                merged_r.append(r)
                                seen_r.add(r.casefold())
                        script_bible['pronoun_rules'] = merged_r[:25]
                    if parsed_bible.get('asr_fixes'):
                        script_bible['asr_fixes'] = parsed_bible['asr_fixes']
                    self.log(
                        f'Hồ sơ kịch bản: {script_bible.get("genre") or style_name} · '
                        f'{len(script_bible.get("characters") or [])} nhân vật · '
                        f'{len(script_bible.get("pronoun_rules") or [])} quy tắc xưng hô · '
                        f'{len(script_bible.get("asr_fixes") or {})} gợi ý sửa nghe nhầm.'
                    )
                    if self.work:
                        try:
                            save_bible = {
                                k: (
                                    {str(ak): av for ak, av in v.items()} if k == 'asr_fixes' and isinstance(v, dict) else v
                                )
                                for k, v in script_bible.items()
                            }
                            save_bible['glossary'] = glossary
                            (self.work / 'script_bible.json').write_text(
                                json.dumps(save_bible, ensure_ascii=False, indent=2), encoding='utf-8',
                            )
                        except OSError:
                            pass
            except Cancelled:
                raise
            except RuntimeError as exc:
                msg_low = str(exc).lower()
                if any(tok in msg_low for tok in ('api key', '401', '403', 'hết hạn mức', 'không được google gemini api hỗ trợ')):
                    raise
                self.log(f'{label}: bỏ qua bước phân tích trước ({exc}), chuyển thẳng sang dịch toàn bài…')
            self.progress(43)

        prev_context: list[tuple[str, str]] = []

        def translate_chunk(
            chunk: list[tuple[int, Segment]],
            *,
            next_context: list[str] | None = None,
            depth: int = 0,
        ) -> dict[int, str]:
            expected_ids = [seg_id for seg_id, _ in chunk]
            collected: dict[int, str] = {}
            for retry in range(2):
                self.check()
                pending = [(seg_id, seg) for seg_id, seg in chunk if seg_id not in collected]
                if not pending:
                    break
                pending_ids = [seg_id for seg_id, _ in pending]
                sys_p, usr_p = _build_translation_prompt(
                    pending, style_key, prev_context, glossary,
                    next_context=next_context,
                    script_bible=script_bible or None,
                    user_context=user_context,
                    title=video_title,
                    strict_retry=(retry > 0),
                )
                try:
                    raw = invoke_llm(sys_p, usr_p)
                except (_ContentBlockedError, _TruncatedResponseError) as exc:
                    if len(pending) > 1 and depth < 6:
                        self.log(f'{label}: {exc} Tự chia nhỏ đoạn {pending_ids[0]}–{pending_ids[-1]} để dịch tiếp…')
                        break
                    if len(pending) == 1:
                        self.log(f'Cảnh báo đoạn {pending_ids[0]}: {exc} Giữ im lặng đoạn này để không gián đoạn cả video.')
                        collected[pending_ids[0]] = ''
                        return collected
                    raise
                try:
                    parsed, new_gloss = _parse_translation_json(raw, expected_ids=pending_ids)
                except ValueError as exc:
                    if retry == 0:
                        self.log(f'{label}: JSON phản hồi chưa chuẩn ({exc}), thử yêu cầu lại…')
                        continue
                    if depth < 6 and len(pending) > 1:
                        break
                    if len(pending) == 1:
                        self.log(f'Cảnh báo đoạn {pending_ids[0]}: AI không trả về JSON hợp lệ ({exc}), bỏ qua đoạn này.')
                        collected[pending_ids[0]] = ''
                        return collected
                    raise RuntimeError(f'{label}: Không đọc được bản dịch JSON hợp lệ ({exc}).') from exc
                for k, v in new_gloss.items():
                    if k not in glossary:
                        glossary[k] = v
                for seg_id in pending_ids:
                    if seg_id in parsed:
                        val = parsed[seg_id]
                        if retry == 0 and val and _is_untranslated_chinese(val):
                            continue
                        collected[seg_id] = val
                if len(collected) == len(expected_ids):
                    return collected
                if retry == 0:
                    self.log(f'{label}: còn thiếu {len(expected_ids) - len(collected)}/{len(expected_ids)} câu, tự dịch bù…')

            missing = [(seg_id, seg) for seg_id, seg in chunk if seg_id not in collected]
            if missing:
                if depth < 6 and len(missing) > 1:
                    mid = len(missing) // 2
                    collected.update(translate_chunk(missing[:mid], next_context=[s.zh for _, s in missing[mid:mid + LLM_LOOKAHEAD]], depth=depth + 1))
                    collected.update(translate_chunk(missing[mid:], next_context=next_context, depth=depth + 1))
                elif len(missing) == 1:
                    seg_id, seg = missing[0]
                    self.log(f'Cảnh báo đoạn {seg_id}: AI bỏ sót câu này ("{seg.zh[:40]}"), giữ im lặng để hoàn tất video.')
                    collected[seg_id] = ''
                else:
                    raise RuntimeError(
                        f'{label}: Bản dịch thiếu {len(missing)} đoạn ({[i for i, _ in missing[:5]]}). '
                        'Thử đổi model hoặc chạy lại.'
                    )
            return collected

        # Stage 2: Translate full video at once (<= LLM_BATCH_SIZE) or in large 2-way context batches.
        empty_count = 0
        batch_index = 0
        for offset in range(0, total, LLM_BATCH_SIZE):
            self.check()
            if provider in ('gemini', 'openai') and (batch_index > 0 or total >= 4):
                if self.stop.wait(0.8):
                    raise Cancelled('Đã yêu cầu dừng.')
            batch_index += 1
            batch_rows = rows[offset:offset + LLM_BATCH_SIZE]
            indexed = [(offset + i + 1, seg) for i, seg in enumerate(batch_rows)]
            next_start = offset + len(batch_rows)
            next_ctx = [seg.zh for seg in rows[next_start:next_start + LLM_LOOKAHEAD]]
            if total <= LLM_BATCH_SIZE:
                self.stage(f'{label} · Dịch toàn bài ({total} câu)')
            else:
                self.stage(f'{label} · Dịch ngữ cảnh đoạn {offset + 1}–{offset + len(batch_rows)}/{total}')
            translated_map = translate_chunk(indexed, next_context=next_ctx)
            for seg_id, seg in indexed:
                cleaned = translated_map.get(seg_id, '').strip()
                if not cleaned:
                    empty_count += 1
                    self.log(f'Cảnh báo đoạn {seg_id}: bản dịch rỗng ("{seg.zh[:40]}"), sẽ bỏ qua giọng đọc đoạn này.')
                else:
                    prev_context.append((seg.zh, cleaned))
                seg.vi = cleaned
            prev_context = prev_context[-LLM_LOOKBEHIND:]
            self.progress(43 + 10 * (offset + len(batch_rows)) / max(1, total))
            self.log(f'{label} ({active_model}): đã dịch {offset + len(batch_rows)}/{total} đoạn.')
        if rows and empty_count == len(rows):
            raise RuntimeError(f'{label}: Tất cả bản dịch đều rỗng; kiểm tra model dịch.')

        # Stage 3: Whole-script proofread & pronoun/timing consistency polish.
        if self.cfg.translator_proofread and total >= 4:
            self.check()
            self.stage(f'{label} · Rà soát & chuẩn hóa toàn bài')
            proof_batch = max(LLM_BATCH_SIZE, 150)
            total_fixed = 0
            for offset in range(0, total, proof_batch):
                self.check()
                if provider in ('gemini', 'openai'):
                    if self.stop.wait(0.6):
                        raise Cancelled('Đã yêu cầu dừng.')
                sub = [(offset + i + 1, seg) for i, seg in enumerate(rows[offset:offset + proof_batch]) if seg.vi.strip()]
                if not sub:
                    continue
                valid_ids = {sid for sid, _ in sub}
                p_sys, p_usr = _build_proofread_prompt(
                    sub, style_key, script_bible or None, glossary, user_context=user_context,
                )
                try:
                    raw_proof = invoke_llm(p_sys, p_usr)
                    fixes = _parse_proofread_fixes(raw_proof, valid_ids)
                except Cancelled:
                    raise
                except Exception as exc:
                    self.log(f'{label}: bỏ qua lượt rà soát ({exc}), giữ nguyên bản dịch đã hoàn tất.')
                    break
                for sid, fixed_vi in fixes.items():
                    if rows[sid - 1].vi != fixed_vi:
                        rows[sid - 1].vi = fixed_vi
                        total_fixed += 1
            self.log(f'{label}: đã rà soát toàn bài ({total_fixed}/{total} câu được tinh chỉnh tự nhiên hơn).')
            self.progress(56)

        if series_name:
            try:
                merge_series_memory(series_name, script_bible, glossary)
                self.log(
                    f'Đã lưu bộ nhớ bộ phim "{series_name}" '
                    f'({len(script_bible.get("characters") or [])} nhân vật, {len(glossary)} thuật ngữ).'
                )
            except OSError as exc:
                self.log(f'Cảnh báo: không lưu được bộ nhớ bộ phim "{series_name}" ({exc}).')

    def _translate_marian(self, rows: list[Segment]):
        self.stage('MarianMT · Nạp thư viện dịch')
        try:
            import torch
            from transformers import MarianMTModel, MarianTokenizer
        except (ImportError, OSError, RuntimeError) as exc:
            raise RuntimeError(f'MarianMT không nạp được thư viện dịch. Hãy kiểm tra bộ cài DoRa Studio. Chi tiết: {exc}') from exc

        self.stage('MarianMT · Kiểm tra và tải mô hình nếu thiếu')
        model_dir = _marian_model_dir(self.cfg.model, self.log)
        self.check()

        def _load_marian(folder: Path):
            self.stage('MarianMT · Nạp bộ tách từ')
            tok = MarianTokenizer.from_pretrained(str(folder), local_files_only=True)
            self.stage('MarianMT · Nạp trọng số')
            mdl = MarianMTModel.from_pretrained(str(folder), local_files_only=True).eval()
            return tok, mdl

        try:
            tokenizer, model = _load_marian(model_dir)
        except (OSError, RuntimeError, ValueError, TypeError, KeyError, AssertionError) as exc:
            if Path(self.cfg.model).is_dir() or os.environ.get('HF_HUB_OFFLINE', '').lower() in ('1', 'true', 'yes'):
                raise RuntimeError(
                    f'MarianMT tìm thấy tệp nhưng không nạp được mô hình từ {model_dir}. '
                    f'Kiểm tra tính toàn vẹn của bộ mô hình và phiên bản thư viện dịch. Chi tiết: {exc}'
                ) from exc
            self.log(f'MarianMT: tệp mô hình trong cache lỗi ({exc}); đang tải lại sạch…')
            model_dir = _marian_model_dir(self.cfg.model, self.log, force=True)
            self.check()
            try:
                tokenizer, model = _load_marian(model_dir)
            except (OSError, RuntimeError, ValueError, TypeError, KeyError, AssertionError) as retry_exc:
                raise RuntimeError(
                    f'MarianMT vẫn không nạp được mô hình từ {model_dir} sau khi tải lại. '
                    f'Kiểm tra ổ đĩa hoặc Windows Defender. Chi tiết: {retry_exc}'
                ) from retry_exc
        empty_count = 0
        with torch.inference_mode():
            for offset in range(0, len(rows), 8):
                self.check()
                batch = rows[offset:offset+8]
                self.stage(f'MarianMT · Dịch đoạn {offset + 1}–{offset + len(batch)}/{len(rows)}')
                tokens = tokenizer([r.zh for r in batch], return_tensors='pt', padding=True,
                                   truncation=True, max_length=512)
                generated = model.generate(**tokens, max_new_tokens=256, num_beams=4)
                texts = tokenizer.batch_decode(generated, skip_special_tokens=True)
                if len(texts) != len(batch):
                    raise RuntimeError('Bản dịch thiếu kết quả; kiểm tra mô hình.')
                for idx, (r, text) in enumerate(zip(batch, texts), start=offset + 1):
                    cleaned = text.strip()
                    if not cleaned:
                        empty_count += 1
                        self.log(f'Cảnh báo đoạn {idx}: bản dịch rỗng ("{r.zh[:40]}"), sẽ bỏ qua giọng đọc đoạn này.')
                    r.vi = cleaned
                self.progress(40 + 15 * (offset+len(batch))/len(rows))
                self.log(f'Dịch {offset+len(batch)}/{len(rows)} đoạn.')
        if rows and empty_count == len(rows):
            raise RuntimeError('Tất cả bản dịch đều rỗng; kiểm tra mô hình dịch.')

    def voice_model(self):
        if self.cfg.tts_provider == 'piper':
            return load_voice(self.cfg.voice, self.cfg.speaker_id, self.stage)
        if self.cfg.tts_provider == 'vieneu':
            voice_code, _ = select_online_voice('vieneu', self.cfg.tts_voice)
            return load_vieneu_voice(voice_code, mode=self.cfg.vieneu_mode, stage=self.stage)
        label = TTS_PROVIDER_LABELS.get(self.cfg.tts_provider, self.cfg.tts_provider)
        voice_code, voice_label = select_online_voice(self.cfg.tts_provider, self.cfg.tts_voice)
        if self.cfg.tts_provider in ('fpt', 'viettel') and not (self.cfg.tts_api_key or '').strip():
            raise RuntimeError(f'Chưa nhập API Key / Token cho {label}. Hãy dán key vào mục Giọng đọc.')
        self.stage(f'{label} · Sẵn sàng giọng {voice_label}')
        if self.cfg.tts_provider == 'edge':
            return {'provider': 'edge', 'voice': voice_code, 'dead_voices': set(), 'piper': None}
        return (self.cfg.tts_provider, voice_code)

    def synthesize(self, voice, text, path):
        self.check()
        if self.cfg.tts_provider == 'piper':
            synthesize_voice(voice, self.cfg.speaker_id, text, path, speed=self.cfg.voice_speed)
            return
        if self.cfg.tts_provider == 'vieneu':
            synthesize_vieneu_voice(voice, text, path, speed=self.cfg.voice_speed)
            return
        if self.cfg.tts_provider == 'edge':
            state = voice if isinstance(voice, dict) else {'provider': 'edge', 'voice': self.cfg.tts_voice, 'dead_voices': set(), 'piper': None}
            if state.get('piper') is not None:
                synthesize_voice(state['piper'], self.cfg.speaker_id, text, path, speed=self.cfg.voice_speed)
                return
            try:
                synthesize_online_voice(
                    'edge',
                    state.get('voice') or self.cfg.tts_voice,
                    text,
                    path,
                    speed=self.cfg.voice_speed,
                    pitch=self.cfg.tts_pitch,
                    stop=self.stop,
                    log=self.log,
                    allow_skip=True,
                    edge_state=state,
                )
                return
            except Cancelled:
                raise
            except RuntimeError as exc:
                # Microsoft Edge blocked/overloaded across all Edge voices on this network:
                # seamlessly switch to bundled Piper Offline so 5+ minutes of Whisper/AI/Demucs work isn't lost!
                spec = select_voice(self.cfg.voice, self.cfg.speaker_id)
                self.log(
                    f'Cảnh báo: Microsoft Edge Neural đang bị chặn/quá tải trên mạng này ({exc}). '
                    f'Tự động chuyển sang giọng dự phòng Piper Offline ({spec.describe(self.cfg.speaker_id)}) '
                    'để hoàn tất xuất video!'
                )
                piper_voice = load_voice(self.cfg.voice, self.cfg.speaker_id, self.stage)
                state['piper'] = piper_voice
                self.stage('Piper (Dự phòng) · Lồng tiếng và căn thời gian')
                synthesize_voice(piper_voice, self.cfg.speaker_id, text, path, speed=self.cfg.voice_speed)
                return
        synthesize_online_voice(
            self.cfg.tts_provider,
            self.cfg.tts_voice,
            text,
            path,
            speed=self.cfg.voice_speed,
            pitch=self.cfg.tts_pitch,
            api_key=self.cfg.tts_api_key,
            stop=self.stop,
            log=self.log,
            allow_skip=True,
        )

    def separate(self, audio: Path) -> Path:
        if self.cfg.music_mode == 'fast':
            self.stage('FFmpeg · Tách nhạc nền siêu tốc')
            bg = self.work / 'background_fast.wav'
            self.ff(
                '-i', audio,
                '-af', 'stereotools=mlev=0.08:slev=1.0,highpass=f=70,lowpass=f=12000',
                '-ac', '2', '-ar', '44100', '-c:a', 'pcm_s16le', bg,
            )
            if not bg.is_file():
                raise RuntimeError('FFmpeg không tạo được nhạc nền nhanh.')
            return bg

        jobs = _demucs_jobs()
        self.stage(f'Demucs · Tách nhạc nền trên CPU ({jobs} luồng)')
        # Remove zero-byte partial checkpoints from interrupted prior runs.
        checkpoints = Path(self.env.get('TORCH_HOME', str(DATA / 'models' / 'torch'))) / 'hub' / 'checkpoints'
        if checkpoints.is_dir():
            for path in checkpoints.glob('*'):
                try:
                    if path.is_file() and path.stat().st_size == 0:
                        path.unlink()
                except OSError:
                    pass
        self.env['TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD'] = '1'
        self.run_command([
            python_cli(), '-m', 'demucs', '-n', 'htdemucs', '--two-stems=vocals',
            '-d', 'cpu', '-j', str(jobs), '--shifts', '0', '--overlap', '0.1',
            '-o', str(self.work / 'stems'), str(audio),
        ])
        bg = self.work / 'stems' / 'htdemucs' / audio.stem / 'no_vocals.wav'
        if not bg.is_file():
            raise RuntimeError('Demucs không tạo được nhạc nền. Không tự thay bằng âm thanh gốc để tránh lẫn tiếng Trung.')
        return bg

    def dub(self, rows: list[Segment], duration: float, outpath: Path):
        voice = self.voice_model()
        try:
            engine_label = 'Piper' if self.cfg.tts_provider == 'piper' else TTS_PROVIDER_LABELS.get(self.cfg.tts_provider, self.cfg.tts_provider)
            self.stage(f'{engine_label} · Lồng tiếng và căn thời gian')
            total = round(duration * RATE)
            gap_pad = round(0.04 * RATE)
            cursor = 0
            online_calls = 0
            with wave.open(str(outpath), 'wb') as out:
                out.setnchannels(1); out.setsampwidth(2); out.setframerate(RATE)
                for i, s in enumerate(rows, 1):
                    self.check()
                    start = max(cursor, round(s.start * RATE))
                    natural_end = min(total, round(s.end * RATE))
                    next_start = round(rows[i].start * RATE) if i < len(rows) else total
                    max_end = max(natural_end, min(total, next_start - gap_pad if i < len(rows) else total))
                    if max_end <= start:
                        continue
                    if not s.vi.strip():
                        if natural_end > cursor:
                            silence(out, natural_end - cursor)
                            cursor = natural_end
                        self.progress(65 + 23 * i / len(rows))
                        continue
                    edge_still_online = (
                        self.cfg.tts_provider == 'edge'
                        and not (isinstance(voice, dict) and voice.get('piper') is not None)
                    )
                    if edge_still_online and online_calls > 0:
                        if self.stop.wait(0.35):
                            raise Cancelled('Đã yêu cầu dừng.')
                    online_calls += 1
                    mp3, pcm = self.work / 'tts_source.wav', self.work / 'tts.wav'
                    self.synthesize(voice, s.vi, mp3)
                    self.check()
                    actual = _wav_duration(mp3)
                    if actual is None:
                        try:
                            data = self.probe(mp3)
                            actual = float((data.get('format') or {}).get('duration', 0))
                        except (RuntimeError, ValueError, TypeError):
                            actual = 0.0
                    if not math.isfinite(actual) or actual <= 0:
                        self.log(f'Cảnh báo đoạn {i}: không tạo được giọng đọc (có thể chỉ có dấu câu), giữ im lặng đoạn này.')
                        if natural_end > cursor:
                            silence(out, natural_end - cursor)
                            cursor = natural_end
                        self.progress(65 + 23 * i / len(rows))
                        continue
                    natural_slot = max(0.0, (natural_end - start) / RATE)
                    if actual <= natural_slot and natural_end > start:
                        end = natural_end
                    else:
                        end = max(natural_end, min(max_end, start + math.ceil(actual * RATE)))
                    slot = (end - start) / RATE
                    factor = max(1.0, actual / slot * 1.03) if actual > slot else 1.0
                    if factor > 1.6:
                        self.log(f'Cảnh báo đoạn {i}: lời Việt dài, cần tăng tốc {factor:.2f}x; nên kiểm tra lại.')
                    needed_frames = end - start
                    frames = _read_pcm_at_rate(mp3, RATE, needed_frames) if factor == 1.0 else None
                    if frames is None:
                        af = f'{atempo_filters(factor)},apad' if factor > 1.0 else 'apad'
                        self.ff('-i', mp3, '-af', af, '-t', f'{slot:.8f}', '-ar', RATE, '-ac', '1', '-c:a', 'pcm_s16le', pcm)
                        with wave.open(str(pcm), 'rb') as part:
                            frames = part.readframes(needed_frames)
                    silence(out, start - cursor)
                    out.writeframesraw(frames)
                    silence(out, needed_frames - len(frames) // 2)
                    cursor = end
                    self.progress(65 + 23 * i / len(rows))
                    if i == len(rows) or i % 5 == 0:
                        self.log(f'Lồng tiếng {i}/{len(rows)} đoạn.')
                silence(out, total - cursor)
        finally:
            if self.cfg.tts_provider == 'vieneu':
                close_vieneu_voice(voice)

    def _render_mp4(self, filename: str, *args, cwd=None):
        staged = self.work / filename
        self.ff(*args, staged, cwd=cwd)
        self.check()
        if not staged.is_file() or staged.stat().st_size == 0:
            raise RuntimeError(f'FFmpeg không tạo được tệp video {filename}.')
        staged.replace(self.dest / filename)

    def _cleanup_work(self):
        try:
            if (self.work / 'process.log').exists():
                shutil.copyfile(self.work / 'process.log', self.dest / 'process.log')
            shutil.rmtree(self.work)
        except OSError as exc:
            self.log(f'Video đã xuất. Không dọn được thư mục tạm {self.work}: {exc}')

    def run(self) -> Path:
        dest = new_destination(self.cfg.output)
        self.log(f'Thư mục kết quả: {dest}')
        for phase in PHASES:
            self.run_phase(phase, dest)
        return dest

    def run_phase(self, phase: str, dest: Path):
        """Use data files between phases so Windows can release each AI runtime."""
        self.check()
        if not 0 <= self.cfg.music_volume <= 1 or not 0 <= self.cfg.mask_percent <= 40:
            raise ValueError('Cấu hình âm lượng hoặc vùng che không hợp lệ.')
        self.dest = dest
        self.work = dest / '_work'
        if phase == 'recognize':
            self._recognize()
        elif phase == 'translate':
            rows = self._read_rows(self.work / 'recognized.json')
            self.translate(rows)
            self.check()
            self.save_translated(dest, rows)
        elif phase == 'render':
            media = json.loads((self.work / 'media.json').read_text(encoding='utf-8'))
            self._render(self._read_rows(dest / 'transcript.json'), **media)
        else:
            raise ValueError(f'Bước xử lý không hợp lệ: {phase}')

    @staticmethod
    def _read_rows(path: Path) -> list[Segment]:
        return [Segment(**item) for item in json.loads(path.read_text(encoding='utf-8'))]

    @staticmethod
    def _save_rows(path: Path, rows: list[Segment]):
        path.write_text(json.dumps([vars(s) for s in rows], ensure_ascii=False, indent=2), encoding='utf-8')

    @classmethod
    def save_translated(cls, dest: Path, rows: list[Segment]):
        write_srt(dest / 'subtitle_vi.srt', rows, 'vi')
        cls._save_rows(dest / 'transcript.json', rows)

    def _recognize(self):
        self.work.mkdir()
        source = self.acquire(); self.progress(5)
        title = self._read_video_title(source)
        self.stage('FFprobe · Kiểm tra video và âm thanh')
        info = self.probe(source)
        streams = info.get('streams') or []
        vs = next((
            stream for stream in streams
            if stream.get('codec_type') == 'video' and not (stream.get('disposition') or {}).get('attached_pic')
        ), None)
        if not vs or not any(stream.get('codec_type') == 'audio' for stream in streams):
            raise RuntimeError('Video cần có hình ảnh và ít nhất một luồng âm thanh.')
        duration = _media_duration(vs, info)
        tw, th = _render_size(vs, keep_resolution=self.cfg.keep_resolution)
        _check_audio_space(self.work, duration, self.cfg.keep_music)
        self.stage('FFmpeg · Trích âm thanh')
        audio = self.work / 'original.wav'
        self.ff('-i', source, '-map', '0:a:0', '-vn', '-af', 'aresample=async=1:first_pts=0,apad', '-t', str(duration), '-ac','2','-ar','44100','-c:a','pcm_s16le',audio)
        asr_audio = audio
        demucs_bg: str | None = None
        if self.cfg.keep_music and self.cfg.music_mode == 'demucs':
            # Separate once up front when Demucs is already enabled: Whisper hears clean vocals.wav
            # and render reuses no_vocals.wav with zero extra separation work.
            self.progress(11)
            bg = self.separate(audio)
            demucs_bg = str(bg)
            vocals = Path(bg).parent / 'vocals.wav'
            if vocals.is_file() and vocals.stat().st_size > 0:
                asr_audio = vocals
                self.log('Whisper: nhận diện trên giọng nói đã tách sạch nhạc nền (vocals.wav).')
        self.progress(15)
        rows = self.transcribe(asr_audio, duration)
        write_srt(self.dest / 'subtitle_zh.srt', rows, 'zh')
        self._save_rows(self.work / 'recognized.json', rows)
        media = dict(
            source=str(source), duration=duration, tw=tw, th=th,
            video_index=vs['index'], title=title, demucs_bg=demucs_bg,
        )
        (self.work / 'media.json').write_text(json.dumps(media, ensure_ascii=False), encoding='utf-8')

    def _encode_mp4(self, filename: str, source_path: str, mix_path: str, video_index: int,
                    vf: str, duration: float, enc_label: str, enc_args: list[str], *, cwd=None) -> tuple[str, list[str]]:
        base_pre = ['-i', source_path, '-i', mix_path, '-map', f'0:{video_index}', '-map', '1:a:0', '-vf', vf]
        base_post = ['-c:a', 'aac', '-b:a', '192k', '-t', str(duration), '-movflags', '+faststart']
        try:
            self._render_mp4(filename, *base_pre, *enc_args, *base_post, cwd=cwd)
            return enc_label, enc_args
        except RuntimeError as exc:
            if enc_label == _CPU_VIDEO_ENCODER[0]:
                raise
            self.log(f'Cảnh báo: bộ mã hóa {enc_label} gặp lỗi ({exc}); tự chuyển sang CPU libx264 (veryfast)…')
            cpu_label, cpu_args = _CPU_VIDEO_ENCODER[0], list(_CPU_VIDEO_ENCODER[1])
            self._render_mp4(filename, *base_pre, *cpu_args, *base_post, cwd=cwd)
            return cpu_label, cpu_args

    def _render(self, rows, source, duration, tw, th, video_index, title='', demucs_bg=None, **_extra):
        audio = self.work / 'original.wav'
        background = None
        if self.cfg.keep_music and self.cfg.music_mode != 'off':
            if demucs_bg and self.cfg.music_mode == 'demucs' and Path(demucs_bg).is_file():
                background = Path(demucs_bg)
                self.log('Tái sử dụng nhạc nền Demucs đã tách ở bước nhận diện.')
            else:
                background = self.separate(audio)
            self.stage('FFmpeg · Chuẩn bị nhạc nền')
            self.ff('-i',background,'-af','apad','-t',str(duration),'-c:a','pcm_s16le',self.dest/'background.wav')
            background = self.dest / 'background.wav'
        self.progress(65)
        voice = self.dest / 'voice_vi.wav'
        self.dub(rows,duration,voice)
        spec = select_voice(self.cfg.voice, self.cfg.speaker_id)
        details = dict(voice=spec.key, speaker_id=self.cfg.speaker_id, voice_speed=self.cfg.voice_speed,
                       label=spec.describe(self.cfg.speaker_id), revision=VOICE_REVISION, output_sample_rate=RATE)
        (self.dest / 'voice.json').write_text(json.dumps(details, ensure_ascii=False, indent=2), encoding='utf-8')
        self.stage('FFmpeg · Ghép âm thanh tiếng Việt')
        mix = self.dest / 'audio_mix.wav'
        if background:
            self.ff('-i',voice,'-i',background,'-filter_complex',f'[0:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.0[v];[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={self.cfg.music_volume:.4f}[b];[v][b]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:latency=1[a]', '-map','[a]','-c:a','pcm_s16le',mix)
        else:
            self.ff('-i',voice,'-ac','2','-ar','44100','-c:a','pcm_s16le',mix)
        vf=f'scale={tw}:{th}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,setsar=1'
        if self.cfg.mask_percent:
            band = max(2, int(th*self.cfg.mask_percent/100)//2*2)
            vf += f',drawbox=x=0:y={th-band}:w=iw:h={band}:color=black:t=fill'
        source_path = str(Path(source).resolve())
        mix_path = str(mix.resolve())
        enc_label, enc_args = _detect_video_encoder(self.ffmpeg, self.env, allow_hw=self.cfg.hw_encode)
        self.log(f'Xuất video {tw}×{th} bằng {enc_label}.')
        want_clean = self.cfg.export_clean or not self.cfg.burn
        if want_clean:
            self.stage(f'FFmpeg · Xuất video_vi_clean.mp4 ({enc_label})')
            enc_label, enc_args = self._encode_mp4(
                'video_vi_clean.mp4', source_path, mix_path, video_index, vf, duration, enc_label, enc_args,
            )
        self.progress(92 if (want_clean and self.cfg.burn) else 95)
        if self.cfg.burn:
            self.stage(f'FFmpeg · Xuất video_vi_sub.mp4 ({enc_label})')
            # Relative ASCII subtitle filename avoids Windows drive-colon escaping;
            # render directly from source to avoid a second lossy H.264 re-encode.
            style = _subtitle_style(tw, th, self.cfg.mask_percent)
            vf_sub = f"{vf},subtitles=subtitle_vi.srt:force_style='{style}'"
            self._encode_mp4(
                'video_vi_sub.mp4', source_path, mix_path, video_index, vf_sub, duration, enc_label, enc_args,
                cwd=self.dest,
            )
        self.check()
        self._cleanup_work()
        self.progress(100)
        self.log('Hoàn tất. Kiểm tra bản dịch và nghe thử trước khi đăng.')
