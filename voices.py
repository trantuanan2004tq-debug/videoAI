"""Approved Vietnamese Piper voices. Imported by Tk without loading any AI runtime."""
from __future__ import annotations

import hashlib
import wave
from dataclasses import dataclass
from pathlib import Path

REPOSITORY = 'rhasspy/piper-voices'
REVISION = 'e929968c3761f1c281875787685a745863db838d'
DEFAULT_VOICE = 'vi_VN-vais1000-medium'
PREVIEW_TEXT = 'Xin chào! Đây là giọng đọc tiếng Việt của DoRa Studio.'


@dataclass(frozen=True)
class Voice:
    key: str
    label: str
    speakers: int
    rate: int
    note: str
    # Checksums from voices.json at REVISION, for detecting incomplete cache entries.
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
    Voice('vi_VN-vivos-x_low', 'VIVOS', 65, 16000, '16.000 Hz · Dữ liệu CC BY-NC-SA 4.0 (phi thương mại)',
          'd5880d32e340f57489dcb9d4f1f7aa04', '708356072a75e33cff652f1b5d455795'),
)


def select_voice(key: str, speaker_id: int) -> Voice:
    spec = next((v for v in VOICES if v.key == key), None)
    if spec is None:
        raise ValueError('Giọng đọc không có trong danh sách Piper tiếng Việt.')
    if type(speaker_id) is not int or not 0 <= speaker_id < spec.speakers:
        raise ValueError(f'Người đọc không hợp lệ cho {spec.label}.')
    return spec


def _matches(path: Path, expected: str) -> bool:
    digest = hashlib.md5(usedforsecurity=False)
    try:
        with path.open('rb') as f:
            for block in iter(lambda: f.read(1024 * 1024), b''):
                digest.update(block)
    except FileNotFoundError:
        return False
    return digest.hexdigest() == expected


def _asset(name: str, checksum: str, stage) -> Path:
    from huggingface_hub import constants, hf_hub_download
    from huggingface_hub.errors import LocalEntryNotFoundError

    try:
        cached = Path(hf_hub_download(REPOSITORY, name, revision=REVISION, local_files_only=True))
    except LocalEntryNotFoundError:
        cached = None
    if cached is not None and _matches(cached, checksum):
        return cached
    filename = Path(name).name
    if constants.HF_HUB_OFFLINE:
        raise RuntimeError(f'Piper offline thiếu hoặc hỏng {filename}. Kết nối mạng và bấm Nghe thử để tải lại.')
    stage(f'Piper · Tải {filename}')
    try:
        path = Path(hf_hub_download(REPOSITORY, name, revision=REVISION, force_download=cached is not None))
    except (OSError, ValueError, RuntimeError) as exc:
        raise RuntimeError(f'Không tải được {filename}. Kiểm tra mạng và dung lượng ổ đĩa. {exc}') from exc
    if not _matches(path, checksum):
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
    model = _asset(spec.filename, spec.model_md5, stage)
    config = _asset(spec.filename + '.json', spec.config_md5, stage)
    stage(f'Piper · Nạp {spec.describe(speaker_id)}')
    voice = _piper().PiperVoice.load(str(model), config_path=str(config))
    if (voice.config.num_speakers, voice.config.sample_rate) != (spec.speakers, spec.rate):
        raise RuntimeError(f'Cấu hình giọng {spec.label} không khớp mô hình.')
    return voice


def synthesize(voice, speaker_id: int, text: str, path: Path):
    settings = _piper().SynthesisConfig(speaker_id=speaker_id)
    with wave.open(str(path), 'wb') as output:
        # A punctuation-only segment may yield no chunks. Let the timeline keep it silent.
        output.setparams((1, 2, voice.config.sample_rate, 0, 'NONE', ''))
        voice.synthesize_wav(text, output, syn_config=settings)
        return output.getnframes()


def preview(key: str, speaker_id: int, folder: Path, stage):
    voice = load_voice(key, speaker_id, stage)
    stage('Piper · Tạo câu nghe thử')
    sample = folder / 'preview.wav'
    if not synthesize(voice, speaker_id, PREVIEW_TEXT, sample):
        raise RuntimeError('Piper không tạo được âm thanh nghe thử.')
    stage('Piper · Đang phát mẫu')
    try:
        import winsound
        winsound.PlaySound(str(sample), winsound.SND_FILENAME | winsound.SND_NODEFAULT)
    except (ImportError, RuntimeError, OSError) as exc:
        raise RuntimeError('Không phát được mẫu. Kiểm tra thiết bị âm thanh Windows.') from exc
