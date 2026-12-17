from __future__ import annotations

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
import wave
from dataclasses import dataclass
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


def preview_voice(key: str, speaker_id: int, folder: Path, stage, *, speed: float = DEFAULT_VOICE_SPEED):
    rate = normalize_voice_speed(speed)
    voice = load_voice(key, speaker_id, stage)
    stage('Piper · Tạo câu nghe thử')
    sample = folder / 'preview.wav'
    if not synthesize_voice(voice, speaker_id, PREVIEW_TEXT, sample, speed=rate):
        raise RuntimeError('Piper không tạo được âm thanh nghe thử.')
    stage('Piper · Đang phát mẫu')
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
        'xưng hô nhất quán đúng vai vế nhân vật (ta/ngươi, huynh/muội, anh/em, cậu/tớ, ông/cháu...), '
        'giữ chuẩn và nhất quán tên riêng/danh xưng Hán-Việt xuyên suốt video.',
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
        'model': 'gemini-3.8-flash',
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
    'gemini-3.8-flash',
    'gemini-3.5-flash-lite',
    'gemini-3.6-flash',
    'gemini-4-hydrogen',
    'gemini-2.5-flash',
)
LLM_BATCH_SIZE = 25


def default_settings() -> dict:
    return {
        'output': str(Path.home() / 'DoRaStudio'),
        'whisper': 'small',
        'voice': DEFAULT_VOICE,
        'speaker_id': 0,
        'voice_speed': DEFAULT_VOICE_SPEED,
        'keep': True,
        'burn': True,
        'export_clean': False,
        'music': 35.0,
        'mask': 0,
        'cookies': '',
        'translator': 'gemini',
        'translator_style': 'movie',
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
    for key in ('output', 'whisper', 'cookies', 'translator', 'translator_style'):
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
    for key in ('keep', 'burn', 'export_clean'):
        if isinstance(raw.get(key), bool):
            cfg[key] = raw[key]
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
    burn: bool = True
    export_clean: bool = True
    music_volume: float = 0.35
    mask_percent: int = 0  # optional fixed bottom band, not OCR
    cookies_file: Path | None = None
    translator: str = 'marian'
    translator_model: str = ''
    translator_base_url: str = ''
    translator_style: str = 'movie'
    translator_api_key: str = ''
    voice: str = DEFAULT_VOICE
    speaker_id: int = 0
    voice_speed: float = DEFAULT_VOICE_SPEED

    def __post_init__(self):
        select_voice(self.voice, self.speaker_id)
        self.voice_speed = normalize_voice_speed(self.voice_speed)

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


def _marian_model_dir(model: str, log: Callable[[str], None]) -> Path:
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

    detail = f'Thiếu tệp hoặc có tệp rỗng: {", ".join(missing)}.' if missing else 'Chưa có mô hình trong bộ nhớ đệm.'
    if constants.HF_HUB_OFFLINE:
        raise RuntimeError(f'MarianMT chưa sẵn sàng để chạy offline. {detail} Kết nối Internet để tải mô hình một lần.')

    log(f'MarianMT: đang tải mô hình {model}. {detail}')
    try:
        # A zero-byte file can still be registered in the Hub cache.
        force_download = cached is not None and any(
            path.is_file() and path.stat().st_size == 0
            for path in (cached / name for name in (*MARIAN_REQUIRED_FILES, *MARIAN_WEIGHTS))
        )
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


def _render_size(stream: dict) -> tuple[int, int]:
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

    if height > width:
        return 1080, 1920
    if height == width:
        return 1080, 1080
    return 1920, 1080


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
    for key in ('OPENAI_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'DORA_TRANSLATOR_API_KEY'):
        env.pop(key, None)
    return env


def _build_translation_prompt(
    batch: list[tuple[int, Segment]],
    style: str,
    prev_context: list[tuple[str, str]],
    glossary: dict[str, str],
    *,
    strict_retry: bool = False,
) -> tuple[str, str]:
    _, style_guide = TRANSLATION_STYLES.get(style, TRANSLATION_STYLES['movie'])
    system_prompt = (
        'Bạn là biên dịch viên chuyên nghiệp dịch phụ đề và kịch bản lồng tiếng từ tiếng Trung sang tiếng Việt.\n'
        f'{style_guide}\n'
        'Quy tắc bắt buộc:\n'
        '1. Dịch theo NGỮ CẢNH XUYÊN SUỐT cả đoạn hội thoại và phần trước đó, tuyệt đối không dịch máy từng từ.\n'
        '2. Giữ nhất quán tên riêng, địa danh, thuật ngữ và cách xưng hô giữa các nhân vật theo bảng glossary và ngữ cảnh trước.\n'
        '3. Căn độ dài câu tiếng Việt gọn gàng theo thời lượng "sec" (giây) và gợi ý "max_words" (số âm tiết tối đa) '
        'để giọng đọc AI lồng tiếng tự nhiên, không bị đọc dồn quá nhanh.\n'
        '4. Giữ nguyên đủ mọi "id" trong danh sách đầu vào, không gộp câu, không bỏ sót, không đổi thứ tự.\n'
        '5. Chỉ trả về tiếng Việt tự nhiên để đọc thành tiếng (không để sót chữ Hán, không ghi chú giải thích trong ngoặc).\n'
        '6. Chỉ xuất DUY NHẤT một đối tượng JSON hợp lệ theo định dạng:\n'
        '{"items": [{"id": 1, "vi": "Lời dịch tiếng Việt"}], "glossary": {"Tên gốc": "Tên Việt"}}'
    )
    if strict_retry:
        system_prompt += (
            '\nQUAN TRỌNG: Lần trước thiếu ID hoặc sai định dạng JSON. '
            'Hãy trả về ĐÚNG JSON thuần túy (không markdown, không văn bản thừa) với ĐẦY ĐỦ tất cả ID được yêu cầu.'
        )

    payload: dict = {}
    if glossary:
        payload['glossary'] = dict(list(glossary.items())[-40:])
    if prev_context:
        payload['previous_lines'] = [{'zh': zh, 'vi': vi} for zh, vi in prev_context[-6:]]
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


def _extract_json_text(raw: str) -> str:
    text = _THINK_RE.sub('', raw or '').strip()
    if '<think>' in text.lower():
        idx = text.lower().find('<think>')
        tail_brace = text.find('{', idx)
        text = text[tail_brace:].strip() if tail_brace >= 0 else text[:idx].strip()
    fence = _FENCE_RE.search(text)
    if fence:
        text = fence.group(1).strip()
    return text


def _parse_translation_json(raw: str) -> tuple[dict[int, str], dict[str, str]]:
    text = _extract_json_text(raw)
    data = None
    for candidate in (text,):
        try:
            data = json.loads(candidate)
            break
        except ValueError:
            pass
    if data is None:
        start_obj, end_obj = text.find('{'), text.rfind('}')
        start_arr, end_arr = text.find('['), text.rfind(']')
        candidates = []
        if 0 <= start_obj < end_obj:
            candidates.append(text[start_obj:end_obj + 1])
        if 0 <= start_arr < end_arr:
            candidates.append(text[start_arr:end_arr + 1])
        for candidate in candidates:
            try:
                data = json.loads(candidate)
                break
            except ValueError:
                continue
    if data is None:
        raise ValueError('Phản hồi AI không phải JSON hợp lệ.')

    items_raw = None
    glossary_raw = {}
    if isinstance(data, dict):
        if isinstance(data.get('items'), list):
            items_raw = data['items']
        elif isinstance(data.get('translations'), list):
            items_raw = data['translations']
        if isinstance(data.get('glossary'), dict):
            glossary_raw = data['glossary']
        if items_raw is None:
            # Handle flat {"1": "Xin chào", ...} fallback
            flat: dict[int, str] = {}
            for k, v in data.items():
                if isinstance(k, str) and k.isdigit() and isinstance(v, str):
                    flat[int(k)] = re.sub(r'\s+', ' ', v).strip()
            if flat:
                return flat, {}
    elif isinstance(data, list):
        items_raw = data

    if not isinstance(items_raw, list):
        raise ValueError('JSON phản hồi thiếu danh sách "items".')

    mapped: dict[int, str] = {}
    for entry in items_raw:
        if not isinstance(entry, dict):
            continue
        raw_id = entry.get('id')
        raw_vi = entry.get('vi') if 'vi' in entry else entry.get('text')
        if raw_id is None or not isinstance(raw_vi, str):
            continue
        try:
            seg_id = int(raw_id)
        except (TypeError, ValueError):
            continue
        mapped[seg_id] = re.sub(r'\s+', ' ', raw_vi).strip()

    glossary: dict[str, str] = {}
    for k, v in glossary_raw.items():
        if isinstance(k, str) and isinstance(v, str):
            ck, cv = k.strip(), re.sub(r'\s+', ' ', v).strip()
            if ck and cv and len(ck) <= 40 and len(cv) <= 60:
                glossary[ck] = cv
    return mapped, glossary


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
    return body.strip()[:300]


class _HttpStatusError(RuntimeError):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code = code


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
        'User-Agent': 'DoRaStudio/2.0',
        **headers,
    }
    for attempt in range(max_retries + 1):
        if stop.is_set():
            raise Cancelled('Đã yêu cầu dừng.')
        req = Request(url, data=body, headers=req_headers, method='POST')
        try:
            with urlopen(req, timeout=timeout) as resp:
                raw = resp.read().decode('utf-8', errors='replace')
            return json.loads(raw)
        except HTTPError as exc:
            code = exc.code
            detail = _extract_http_error_detail(exc)
            if code in (429, 500, 502, 503, 504) and attempt < max_retries:
                retry_after = exc.headers.get('Retry-After') if exc.headers else None
                try:
                    delay = max(1.0, min(45.0, float(retry_after))) if retry_after else float(min(30, 3 * (2 ** attempt)))
                except ValueError:
                    delay = float(min(30, 3 * (2 ** attempt)))
                if log:
                    log(f'AI dịch tạm bận (HTTP {code}), tự thử lại sau {int(delay)}s…')
                if stop.wait(delay):
                    raise Cancelled('Đã yêu cầu dừng.')
                continue
            if code in (401, 403):
                raise _HttpStatusError(
                    code,
                    f'API key không hợp lệ hoặc bị từ chối quyền truy cập (HTTP {code}). '
                    f'Kiểm tra lại API key. {detail}'.strip(),
                ) from exc
            if code == 429:
                raise _HttpStatusError(
                    code,
                    f'Đã chạm giới hạn lượt gọi miễn phí (HTTP 429). Đợi ~1 phút rồi thử lại hoặc đổi sang Groq / Ollama. {detail}'.strip(),
                ) from exc
            raise _HttpStatusError(code, f'Lỗi HTTP {code}: {detail or exc.reason}') from exc
        except (URLError, TimeoutError, OSError) as exc:
            if attempt < max_retries:
                delay = float(2 * (attempt + 1))
                if log:
                    log(f'Lỗi mạng tạm thời ({exc}), thử lại sau {int(delay)}s…')
                if stop.wait(delay):
                    raise Cancelled('Đã yêu cầu dừng.')
                continue
            raise RuntimeError(f'Không kết nối được máy chủ dịch AI: {exc}') from exc
        except ValueError as exc:
            raise RuntimeError(f'Máy chủ dịch AI trả về dữ liệu không phải JSON: {exc}') from exc
    raise RuntimeError('Không nhận được phản hồi từ máy chủ dịch AI.')


def _call_gemini(
    system_prompt: str,
    user_prompt: str,
    model: str,
    api_key: str,
    stop: Event,
    log: Callable[[str], None] | None = None,
) -> tuple[str, str]:
    key = api_key.strip()
    if not key:
        raise RuntimeError('Chưa nhập Gemini API Key. Lấy key miễn phí tại aistudio.google.com/apikey rồi dán vào ứng dụng.')
    requested = (model or PROVIDER_DEFAULTS['gemini']['model']).strip()
    candidates = [requested] + [m for m in GEMINI_FREE_FALLBACKS if m != requested]
    last_404: Exception | None = None
    for idx, candidate in enumerate(candidates):
        url = f'https://generativelanguage.googleapis.com/v1beta/models/{candidate}:generateContent'
        payload = {
            'systemInstruction': {'parts': [{'text': system_prompt}]},
            'contents': [{'role': 'user', 'parts': [{'text': user_prompt}]}],
            'generationConfig': {
                'temperature': 0.25,
                'responseMimeType': 'application/json',
            },
        }
        try:
            data = _http_post_json(url, payload, {'x-goog-api-key': key}, stop, log=log)
        except _HttpStatusError as exc:
            if exc.code == 404 and idx + 1 < len(candidates):
                last_404 = exc
                if log:
                    log(f'Gemini model "{candidate}" chưa khả dụng trên tài khoản này, chuyển sang model miễn phí "{candidates[idx + 1]}"…')
                continue
            raise RuntimeError(f'Gemini API: {exc}') from exc
        cands = data.get('candidates') or []
        parts = (((cands[0] if cands else {}) or {}).get('content') or {}).get('parts') or []
        text = ''.join(p.get('text', '') for p in parts if isinstance(p, dict)).strip()
        if not text:
            block = ((data.get('promptFeedback') or {}).get('blockReason') or '')
            raise RuntimeError(f'Gemini không trả về nội dung dịch{f" ({block})" if block else ""}.')
        return text, candidate
    raise RuntimeError(f'Gemini API: không tìm thấy model miễn phí khả dụng ({last_404}).')


def _openai_chat_url(base_url: str) -> str:
    cleaned = (base_url or PROVIDER_DEFAULTS['openai']['base_url']).strip().rstrip('/')
    if not cleaned:
        cleaned = PROVIDER_DEFAULTS['openai']['base_url']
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
) -> tuple[str, str]:
    key = api_key.strip()
    if not key:
        raise RuntimeError('Chưa nhập API Key cho Groq / OpenAI-compatible. Lấy key miễn phí tại console.groq.com hoặc openrouter.ai.')
    chosen_model = (model or PROVIDER_DEFAULTS['openai']['model']).strip()
    url = _openai_chat_url(base_url)
    headers = {'Authorization': f'Bearer {key}'}
    if 'openrouter.ai' in url.lower():
        headers['HTTP-Referer'] = 'https://github.com/trantuanan2004tq-debug/videoAI'
        headers['X-Title'] = 'DoRa Studio'
    payload = {
        'model': chosen_model,
        'temperature': 0.25,
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
    }
    try:
        data = _http_post_json(url, payload, headers, stop, log=log)
    except _HttpStatusError as exc:
        raise RuntimeError(f'OpenAI/Groq API: {exc}') from exc
    choices = data.get('choices') or []
    message = ((choices[0] if choices else {}) or {}).get('message') or {}
    content = message.get('content')
    if isinstance(content, list):
        content = ''.join(part.get('text', '') for part in content if isinstance(part, dict))
    text = (content or '').strip()
    if not text:
        raise RuntimeError('API tương thích OpenAI không trả về nội dung dịch.')
    return text, chosen_model


def _call_ollama(
    system_prompt: str,
    user_prompt: str,
    model: str,
    base_url: str,
    stop: Event,
    log: Callable[[str], None] | None = None,
) -> tuple[str, str]:
    chosen_model = (model or PROVIDER_DEFAULTS['ollama']['model']).strip()
    root_url = (base_url or PROVIDER_DEFAULTS['ollama']['base_url']).strip().rstrip('/')
    if not root_url:
        root_url = PROVIDER_DEFAULTS['ollama']['base_url']
    url = root_url if root_url.endswith('/api/chat') else f'{root_url}/api/chat'
    payload = {
        'model': chosen_model,
        'stream': False,
        'format': 'json',
        'options': {'temperature': 0.25},
        'messages': [
            {'role': 'system', 'content': system_prompt},
            {'role': 'user', 'content': user_prompt},
        ],
    }
    try:
        data = _http_post_json(url, payload, {}, stop, timeout=180, max_retries=1, log=log)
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
    if provider == 'gemini':
        raw, used_model = _call_gemini(sys_p, usr_p, model, api_key, stop)
    elif provider == 'openai':
        raw, used_model = _call_openai_compat(sys_p, usr_p, model, base_url, api_key, stop)
    elif provider == 'ollama':
        raw, used_model = _call_ollama(sys_p, usr_p, model, base_url, stop)
    else:
        raise ValueError(f'Bộ dịch không hợp lệ: {provider}')
    mapped, _ = _parse_translation_json(raw)
    translated = mapped.get(1, '').strip()
    if not translated:
        raise RuntimeError('Kết nối được nhưng AI không trả về câu dịch mẫu hợp lệ.')
    return f'Kết nối thành công ({used_model})!\nDịch thử: "你好，今天天气真好！" → "{translated}"'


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

    def acquire(self) -> Path:
        source = extract_source(self.cfg.source)
        if urlparse(source).scheme in ('http', 'https'):
            self.stage('yt-dlp · Tải video')
            args = [
                python_cli(), '-m', 'yt_dlp', '--ignore-config', '--no-playlist', '--no-mtime',
                '--match-filters', '!is_live', '--socket-timeout', '30', '--retries', '5',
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
            self.run_command(args)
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
        self.stage(f'Whisper {self.cfg.whisper} · Nạp mô hình')
        try:
            model = WhisperModel(_ct2_model_path(model_dir), device='cpu', compute_type='int8', local_files_only=True)
        except (OSError, RuntimeError, ValueError) as exc:
            if Path(self.cfg.whisper).is_dir() or os.environ.get('HF_HUB_OFFLINE', '').lower() in ('1', 'true', 'yes'):
                raise RuntimeError(
                    f'Whisper không nạp được mô hình từ {model_dir}. '
                    f'Kiểm tra tính toàn vẹn của model.bin và Windows Defender. Chi tiết: {exc}'
                ) from exc
            self.log(f'Whisper {self.cfg.whisper}: tệp mô hình trong cache lỗi ({exc}); đang tải lại sạch…')
            model_dir = _whisper_model_dir(self.cfg.whisper, self.log, self.stage, force=True)
            self.check()
            self.stage(f'Whisper {self.cfg.whisper} · Nạp mô hình')
            try:
                model = WhisperModel(_ct2_model_path(model_dir), device='cpu', compute_type='int8', local_files_only=True)
            except (OSError, RuntimeError, ValueError) as retry_exc:
                raise RuntimeError(
                    f'Whisper vẫn không mở được mô hình tại {model_dir} sau khi tải lại. '
                    f'Kiểm tra Windows Defender / antivirus hoặc dung lượng ổ đĩa. Chi tiết: {retry_exc}'
                ) from retry_exc
        self.check()
        self.stage('Whisper · Nhận diện tiếng Trung trên CPU')
        segments, _ = model.transcribe(str(audio), language='zh', task='transcribe', vad_filter=True, beam_size=5)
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

        self.stage(f'{label} · Chuẩn bị dịch ngữ cảnh ({style_name})')
        self.log(f'Bộ dịch AI: {label} ({active_model}) · Phong cách: {style_name}.')

        def invoke_llm(sys_p: str, usr_p: str) -> str:
            nonlocal active_model
            if provider == 'gemini':
                raw, used = _call_gemini(sys_p, usr_p, active_model, api_key, self.stop, self.log)
            elif provider == 'openai':
                raw, used = _call_openai_compat(sys_p, usr_p, active_model, base_url, api_key, self.stop, self.log)
            else:
                raw, used = _call_ollama(sys_p, usr_p, active_model, base_url, self.stop, self.log)
            active_model = used
            return raw

        glossary: dict[str, str] = {}
        prev_context: list[tuple[str, str]] = []

        def translate_chunk(
            chunk: list[tuple[int, Segment]],
            *,
            depth: int = 0,
        ) -> dict[int, str]:
            expected_ids = [seg_id for seg_id, _ in chunk]
            collected: dict[int, str] = {}
            for retry in range(2):
                self.check()
                pending = [(seg_id, seg) for seg_id, seg in chunk if seg_id not in collected]
                if not pending:
                    break
                sys_p, usr_p = _build_translation_prompt(
                    pending, style_key, prev_context, glossary, strict_retry=(retry > 0),
                )
                raw = invoke_llm(sys_p, usr_p)
                try:
                    parsed, new_gloss = _parse_translation_json(raw)
                except ValueError as exc:
                    if retry == 0:
                        self.log(f'{label}: JSON phản hồi chưa chuẩn ({exc}), thử yêu cầu lại…')
                        continue
                    if depth < 2 and len(pending) > 1:
                        break
                    raise RuntimeError(f'{label}: Không đọc được bản dịch JSON hợp lệ ({exc}).') from exc
                for k, v in new_gloss.items():
                    if k not in glossary:
                        glossary[k] = v
                for seg_id in expected_ids:
                    if seg_id in parsed:
                        collected[seg_id] = parsed[seg_id]
                if len(collected) == len(expected_ids):
                    return collected
                if retry == 0:
                    self.log(f'{label}: còn thiếu {len(expected_ids) - len(collected)}/{len(expected_ids)} câu, tự dịch bù…')

            missing = [(seg_id, seg) for seg_id, seg in chunk if seg_id not in collected]
            if missing:
                if depth < 2 and len(missing) > 1:
                    mid = len(missing) // 2
                    collected.update(translate_chunk(missing[:mid], depth=depth + 1))
                    collected.update(translate_chunk(missing[mid:], depth=depth + 1))
                else:
                    raise RuntimeError(
                        f'{label}: Bản dịch thiếu {len(missing)} đoạn ({[i for i, _ in missing[:5]]}). '
                        'Thử đổi model hoặc chạy lại.'
                    )
            return collected

        empty_count = 0
        total = len(rows)
        for offset in range(0, total, LLM_BATCH_SIZE):
            self.check()
            batch_rows = rows[offset:offset + LLM_BATCH_SIZE]
            indexed = [(offset + i + 1, seg) for i, seg in enumerate(batch_rows)]
            self.stage(f'{label} · Dịch ngữ cảnh đoạn {offset + 1}–{offset + len(batch_rows)}/{total}')
            translated_map = translate_chunk(indexed)
            for seg_id, seg in indexed:
                cleaned = translated_map.get(seg_id, '').strip()
                if not cleaned:
                    empty_count += 1
                    self.log(f'Cảnh báo đoạn {seg_id}: bản dịch rỗng ("{seg.zh[:40]}"), sẽ bỏ qua giọng đọc đoạn này.')
                else:
                    prev_context.append((seg.zh, cleaned))
                seg.vi = cleaned
            prev_context = prev_context[-6:]
            self.progress(40 + 15 * (offset + len(batch_rows)) / max(1, total))
            self.log(f'{label} ({active_model}): đã dịch {offset + len(batch_rows)}/{total} đoạn.')
        if rows and empty_count == len(rows):
            raise RuntimeError(f'{label}: Tất cả bản dịch đều rỗng; kiểm tra model dịch.')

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
        try:
            self.stage('MarianMT · Nạp bộ tách từ')
            tokenizer = MarianTokenizer.from_pretrained(str(model_dir), local_files_only=True)
            self.stage('MarianMT · Nạp trọng số')
            model = MarianMTModel.from_pretrained(str(model_dir), local_files_only=True).eval()
        except (OSError, RuntimeError, ValueError, TypeError, KeyError, AssertionError) as exc:
            raise RuntimeError(
                f'MarianMT tìm thấy tệp nhưng không nạp được mô hình từ {model_dir}. '
                f'Kiểm tra tính toàn vẹn của bộ mô hình và phiên bản thư viện dịch. Chi tiết: {exc}'
            ) from exc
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
        return load_voice(self.cfg.voice, self.cfg.speaker_id, self.stage)

    def synthesize(self, voice, text, path):
        self.check()
        synthesize_voice(voice, self.cfg.speaker_id, text, path, speed=self.cfg.voice_speed)

    def separate(self, audio: Path) -> Path:
        self.stage('Demucs · Tách nhạc nền trên CPU')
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
        self.run_command([python_cli(), '-m', 'demucs', '-n', 'htdemucs', '--two-stems=vocals', '-d', 'cpu', '-j', '1', '-o', str(self.work / 'stems'), str(audio)])
        bg = self.work / 'stems' / 'htdemucs' / audio.stem / 'no_vocals.wav'
        if not bg.is_file():
            raise RuntimeError('Demucs không tạo được nhạc nền. Không tự thay bằng âm thanh gốc để tránh lẫn tiếng Trung.')
        return bg

    def dub(self, rows: list[Segment], duration: float, outpath: Path):
        voice = self.voice_model()
        self.stage('Piper · Lồng tiếng và căn thời gian')
        total = round(duration * RATE)
        gap_pad = round(0.04 * RATE)
        cursor = 0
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
                af = f'{atempo_filters(factor)},apad' if factor > 1.0 else 'apad'
                self.ff('-i', mp3, '-af', af, '-t', f'{slot:.8f}', '-ar', RATE, '-ac', '1', '-c:a', 'pcm_s16le', pcm)
                silence(out, start - cursor)
                with wave.open(str(pcm), 'rb') as part:
                    frames = part.readframes(end - start)
                out.writeframesraw(frames)
                silence(out, end - start - len(frames) // 2)
                cursor = end
                self.progress(65 + 23 * i / len(rows))
                if i == len(rows) or i % 5 == 0:
                    self.log(f'Lồng tiếng {i}/{len(rows)} đoạn.')
            silence(out, total - cursor)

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
            write_srt(dest / 'subtitle_vi.srt', rows, 'vi')
            self._save_rows(dest / 'transcript.json', rows)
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

    def _recognize(self):
        self.work.mkdir()
        source = self.acquire(); self.progress(5)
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
        tw, th = _render_size(vs)
        _check_audio_space(self.work, duration, self.cfg.keep_music)
        self.stage('FFmpeg · Trích âm thanh')
        audio = self.work / 'original.wav'
        self.ff('-i', source, '-map', '0:a:0', '-vn', '-af', 'aresample=async=1:first_pts=0,apad', '-t', str(duration), '-ac','2','-ar','44100','-c:a','pcm_s16le',audio)
        self.progress(15)
        rows = self.transcribe(audio, duration)
        write_srt(self.dest / 'subtitle_zh.srt', rows, 'zh')
        self._save_rows(self.work / 'recognized.json', rows)
        media = dict(source=str(source), duration=duration, tw=tw, th=th, video_index=vs['index'])
        (self.work / 'media.json').write_text(json.dumps(media, ensure_ascii=False), encoding='utf-8')

    def _render(self, rows, source, duration, tw, th, video_index):
        audio = self.work / 'original.wav'
        background = None
        if self.cfg.keep_music:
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
        want_clean = self.cfg.export_clean or not self.cfg.burn
        if want_clean:
            self.stage('FFmpeg · Xuất video_vi_clean.mp4')
            self._render_mp4(
                'video_vi_clean.mp4', '-i', source_path, '-i', mix_path, '-map', f'0:{video_index}', '-map', '1:a:0',
                '-vf', vf, '-c:v', 'libx264', '-preset', 'fast', '-crf', '20', '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-b:a', '192k', '-t', str(duration), '-movflags', '+faststart',
            )
        self.progress(92 if (want_clean and self.cfg.burn) else 95)
        if self.cfg.burn:
            self.stage('FFmpeg · Xuất video_vi_sub.mp4')
            # Relative ASCII subtitle filename avoids Windows drive-colon escaping;
            # render directly from source to avoid a second lossy H.264 re-encode.
            style = _subtitle_style(tw, th, self.cfg.mask_percent)
            vf_sub = f"{vf},subtitles=subtitle_vi.srt:force_style='{style}'"
            self._render_mp4(
                'video_vi_sub.mp4', '-i', source_path, '-i', mix_path, '-map', f'0:{video_index}', '-map', '1:a:0',
                '-vf', vf_sub, '-c:v', 'libx264', '-preset', 'fast', '-crf', '20', '-pix_fmt', 'yuv420p',
                '-c:a', 'aac', '-b:a', '192k', '-t', str(duration), '-movflags', '+faststart',
                cwd=self.dest,
            )
        self.check()
        self._cleanup_work()
        self.progress(100)
        self.log('Hoàn tất. Kiểm tra bản dịch và nghe thử trước khi đăng.')
