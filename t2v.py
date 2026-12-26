"""Text-to-Video storyboard engine: YouTube script extraction, official video APIs, and FFmpeg auto-merge."""
from __future__ import annotations

import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import Callable

import pipeline as _pl
from pipeline import (
    Cancelled,
    _CPU_VIDEO_ENCODER,
    _call_gemini,
    _call_ollama,
    _call_openai_compat,
    _detect_video_encoder,
    _extract_http_error_detail,
    _extract_json_text,
    _http_post_json,
    _loads_lenient_json,
    _strip_secret_env,
    _whisper_cpu_threads,
    _whisper_model_dir,
    _ct2_model_path,
    extract_source,
    load_voice,
    optional_tool,
    python_cli,
    synthesize_online_voice,
    synthesize_voice,
    tool,
)

T2V_PROVIDERS = ('gemini_omni', 'fal', 'gemini_storyboard', 'pollinations')
T2V_PROVIDER_LABELS = {
    'gemini_omni': 'Gemini Omni 1.2',
    'fal': 'fal.ai Video',
    'gemini_storyboard': 'Nano Banana (Ảnh→Vid)',
    'pollinations': 'Pollinations (Free)',
}
T2V_PROVIDER_DEFAULTS = {
    'gemini_omni': {
        'model': 'gemini-omni-1.2-flash',
        'api_key': '',
    },
    'fal': {
        'model': 'kling/v4/text-to-video',
        'api_key': '',
    },
    'gemini_storyboard': {
        'model': 'gemini-nano-banana-3',
        'api_key': '',
    },
    'pollinations': {
        'model': 'flux',
        'api_key': '',
    },
}
T2V_VISUAL_STYLES = {
    'cinematic': (
        'Điện ảnh thực tế',
        'Ultra-realistic cinematic film photography, natural dramatic lighting, shallow depth of field, smooth camera movement, 24fps movie look.',
    ),
    'anime3d': (
        'Hoạt hình 3D',
        'High-end 3D CGI animation (Pixar / Donghua quality), expressive stylized characters, rich volumetric lighting, crisp textures, dynamic camera.',
    ),
    'anime2d': (
        'Anime 2D',
        'Detailed 2D Japanese/Chinese anime art style, vibrant cel-shading, painterly backgrounds, expressive character motion, dramatic anime cinematography.',
    ),
    'documentary': (
        'Tài liệu / Review',
        'Clean modern documentary / explainer visuals, crisp composition, informative B-roll scenes, balanced studio lighting, steady smooth pans.',
    ),
}
T2V_ASPECT_RATIOS = ('16:9', '9:16')
T2V_DURATIONS = (4, 6, 8, 10)
T2V_RESOLUTIONS = ('720p', '1080p')
T2V_SCENE_COUNTS = ('Tự động', '4', '6', '8', '10', '12')

SAMPLE_PROMPT_TEMPLATE = """[CHARACTERS Description]
A cheerful golden retriever puppy with fluffy warm golden fur and bright eyes, wearing a small red bandana. Cinematic daylight, shallow depth of field, realistic 4K film look.
[END CHARACTERS Description]

SCENE 1: Nắng sớm bên cửa sổ
Wide cinematic shot of the golden retriever puppy waking up next to a sunlit window in a cozy wooden living room, gentle dust motes floating in morning sunbeams, slow dolly-in camera.
VOICE: Một buổi sáng nắng nhẹ, chú cún nhỏ thức dậy đầy hào hứng bên khung cửa sổ.

SCENE 2: Chạy trên thảm cỏ xanh
Tracking low-angle shot of the golden retriever puppy happily running across a lush green park lawn, ears bouncing, soft golden morning sunlight, joyful natural ambience.
VOICE: Ra ngoài công viên, chú chạy tung tăng trên bãi cỏ xanh mướt.

SCENE 3: Khám phá bông hoa vàng
Close-up cinematic shot of the puppy gently sniffing a yellow dandelion flower while a white butterfly flutters nearby, soft bokeh background, gentle breeze.
VOICE: Bỗng nhiên, chú dừng lại tò mò ngắm nhìn một chú bướm nhỏ đậu trên cành hoa.
"""


@dataclass
class SceneCard:
    title: str = ''
    prompt: str = ''
    narration: str = ''
    duration: int = 6
    status: str = 'Chưa chạy'
    video_path: str = ''
    error: str = ''

    def to_dict(self) -> dict:
        return {
            'title': self.title,
            'prompt': self.prompt,
            'narration': self.narration,
            'duration': int(self.duration),
            'status': self.status,
            'video_path': self.video_path,
            'error': self.error,
        }

    @classmethod
    def from_dict(cls, raw: dict) -> 'SceneCard':
        try:
            dur = max(3, min(15, int(raw.get('duration', 6))))
        except (TypeError, ValueError):
            dur = 6
        return cls(
            title=str(raw.get('title') or '').strip(),
            prompt=str(raw.get('prompt') or '').strip(),
            narration=str(raw.get('narration') or '').strip(),
            duration=dur,
            status=str(raw.get('status') or 'Chưa chạy').strip(),
            video_path=str(raw.get('video_path') or '').strip(),
            error=str(raw.get('error') or '').strip(),
        )


@dataclass
class StoryboardProject:
    characters: str = ''
    prefix: str = ''
    aspect_ratio: str = '16:9'
    duration: int = 6
    resolution: str = '720p'
    provider: str = 'gemini_omni'
    visual_style: str = 'cinematic'
    auto_merge: bool = True
    add_narration: bool = False
    source_url: str = ''
    source_title: str = ''
    scenes: list[SceneCard] = field(default_factory=list)


def default_t2v_settings() -> dict:
    return {
        'provider': 'gemini_omni',
        'aspect_ratio': '16:9',
        'duration': 6,
        'resolution': '720p',
        'visual_style': 'cinematic',
        'scene_count': 'Tự động',
        'prefix': '',
        'auto_merge': True,
        'add_narration': False,
        'output': str(Path.home() / 'DoRaStudio' / 'TextToVideo'),
        'providers': {k: dict(v) for k, v in T2V_PROVIDER_DEFAULTS.items()},
    }


def load_t2v_settings() -> dict:
    cfg = default_t2v_settings()
    path = _pl.DATA / 't2v_settings.json'
    if not path.is_file():
        return cfg
    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(raw, dict):
            return cfg
    except (OSError, ValueError):
        return cfg
    for key in ('provider', 'aspect_ratio', 'resolution', 'visual_style', 'scene_count', 'prefix', 'output'):
        if isinstance(raw.get(key), str):
            cfg[key] = raw[key]
    if cfg['provider'] not in T2V_PROVIDERS:
        cfg['provider'] = 'gemini_omni'
    if cfg['aspect_ratio'] not in T2V_ASPECT_RATIOS:
        cfg['aspect_ratio'] = '16:9'
    if cfg['resolution'] not in T2V_RESOLUTIONS:
        cfg['resolution'] = '720p'
    if cfg['visual_style'] not in T2V_VISUAL_STYLES:
        cfg['visual_style'] = 'cinematic'
    if isinstance(raw.get('duration'), int) and 3 <= raw['duration'] <= 15:
        cfg['duration'] = raw['duration']
    for key in ('auto_merge', 'add_narration'):
        if isinstance(raw.get(key), bool):
            cfg[key] = raw[key]
    saved_provs = raw.get('providers')
    if isinstance(saved_provs, dict):
        for name, defaults in T2V_PROVIDER_DEFAULTS.items():
            entry = saved_provs.get(name)
            if isinstance(entry, dict):
                merged = dict(defaults)
                for field_name in ('model', 'api_key'):
                    if isinstance(entry.get(field_name), str):
                        merged[field_name] = entry[field_name]
                cfg['providers'][name] = merged
    return cfg


def save_t2v_settings(data: dict) -> Path:
    _pl.DATA.mkdir(parents=True, exist_ok=True)
    target = _pl.DATA / 't2v_settings.json'
    tmp = target.with_suffix('.json.tmp')
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    if sys.platform != 'win32':
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
    os.replace(tmp, target)
    return target


_CHAR_BLOCK_RE = re.compile(
    r'\[CHARACTERS\s+Description\](.*?)\[END\s+CHARACTERS\s+Description\]',
    re.IGNORECASE | re.DOTALL,
)
_SCENE_HEADER_RE = re.compile(
    r'^\s*(?:SCENE|CẢNH|CANH)\s*(\d+)\s*[:.\-–—]?\s*(.*)$',
    re.IGNORECASE,
)
_VOICE_LINE_RE = re.compile(
    r'^\s*(?:VOICE|NARRATION|LỜI\s*THOẠI|LỜI\s*DẪN)\s*[:：]\s*(.+)$',
    re.IGNORECASE,
)


def parse_prompt_txt(text: str, *, default_duration: int = 6) -> tuple[str, list[SceneCard]]:
    """Parse Muse/DoRa multi-scene prompt .txt format into (characters_description, scenes)."""
    raw = (text or '').lstrip('\ufeff').replace('\r\n', '\n').replace('\r', '\n')
    characters = ''
    match = _CHAR_BLOCK_RE.search(raw)
    if match:
        characters = match.group(1).strip()
        body = (raw[:match.start()] + '\n' + raw[match.end():]).strip()
    else:
        body = raw.strip()

    lines = body.splitlines()
    scenes: list[SceneCard] = []
    current_title = ''
    current_prompt: list[str] = []
    current_narration: list[str] = []
    found_header = False

    def flush():
        nonlocal current_title, current_prompt, current_narration
        p_text = '\n'.join(current_prompt).strip()
        n_text = ' '.join(current_narration).strip()
        if p_text or current_title:
            idx = len(scenes) + 1
            title = current_title or f'SCENE {idx}'
            scenes.append(SceneCard(
                title=title,
                prompt=p_text or title,
                narration=n_text,
                duration=default_duration,
            ))
        current_title = ''
        current_prompt = []
        current_narration = []

    for line in lines:
        hdr = _SCENE_HEADER_RE.match(line)
        if hdr:
            found_header = True
            flush()
            num = hdr.group(1)
            rest = hdr.group(2).strip()
            current_title = f'SCENE {num}: {rest}' if rest else f'SCENE {num}'
            continue
        if found_header:
            vm = _VOICE_LINE_RE.match(line)
            if vm:
                current_narration.append(vm.group(1).strip())
            elif line.strip() or current_prompt:
                current_prompt.append(line.rstrip())

    if found_header:
        flush()
        return characters, scenes

    # Fallback when no SCENE headers exist: split by blank lines, or by non-empty lines if single block.
    blocks = [blk.strip() for blk in re.split(r'\n\s*\n+', body) if blk.strip()]
    if len(blocks) == 1 and len(blocks[0].splitlines()) > 1:
        blocks = [ln.strip() for ln in blocks[0].splitlines() if ln.strip()]
    for idx, blk in enumerate(blocks, 1):
        p_lines = []
        n_lines = []
        for ln in blk.splitlines():
            vm = _VOICE_LINE_RE.match(ln)
            if vm:
                n_lines.append(vm.group(1).strip())
            else:
                p_lines.append(ln.strip())
        prompt_text = ' '.join(p_lines).strip()
        if prompt_text:
            scenes.append(SceneCard(
                title=f'SCENE {idx}',
                prompt=prompt_text,
                narration=' '.join(n_lines).strip(),
                duration=default_duration,
            ))
    return characters, scenes


def export_prompt_txt(characters: str, scenes: list[SceneCard]) -> str:
    parts = [
        '[CHARACTERS Description]',
        (characters or '').strip(),
        '[END CHARACTERS Description]',
        '',
    ]
    for idx, card in enumerate(scenes, 1):
        title = card.title.strip()
        if not _SCENE_HEADER_RE.match(title):
            title = f'SCENE {idx}: {title}' if title else f'SCENE {idx}'
        parts.append(title)
        if card.prompt.strip():
            parts.append(card.prompt.strip())
        if card.narration.strip():
            parts.append(f'VOICE: {card.narration.strip()}')
        parts.append('')
    return '\n'.join(parts).strip() + '\n'


def compose_scene_prompt(card: SceneCard, *, characters: str = '', prefix: str = '') -> str:
    bits: list[str] = []
    if prefix and prefix.strip():
        bits.append(prefix.strip())
    if characters and characters.strip():
        bits.append(f'Consistent characters & style: {characters.strip()}')
    if card.prompt and card.prompt.strip():
        bits.append(card.prompt.strip())
    elif card.title and card.title.strip():
        bits.append(card.title.strip())
    return '\n'.join(bits).strip()


def save_t2v_project(path: Path, project: StoryboardProject) -> Path:
    data = {
        'version': 1,
        'characters': project.characters,
        'prefix': project.prefix,
        'aspect_ratio': project.aspect_ratio,
        'duration': project.duration,
        'resolution': project.resolution,
        'provider': project.provider,
        'visual_style': project.visual_style,
        'auto_merge': project.auto_merge,
        'add_narration': project.add_narration,
        'source_url': project.source_url,
        'source_title': project.source_title,
        'scenes': [s.to_dict() for s in project.scenes],
    }
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    return path


def load_t2v_project(path: Path) -> StoryboardProject:
    raw = json.loads(Path(path).read_text(encoding='utf-8'))
    if not isinstance(raw, dict):
        raise ValueError('Tệp dự án Text-to-Video không hợp lệ.')
    scenes = [SceneCard.from_dict(item) for item in (raw.get('scenes') or []) if isinstance(item, dict)]
    return StoryboardProject(
        characters=str(raw.get('characters') or ''),
        prefix=str(raw.get('prefix') or ''),
        aspect_ratio=str(raw.get('aspect_ratio') or '16:9') if raw.get('aspect_ratio') in T2V_ASPECT_RATIOS else '16:9',
        duration=int(raw.get('duration') or 6),
        resolution=str(raw.get('resolution') or '720p') if raw.get('resolution') in T2V_RESOLUTIONS else '720p',
        provider=str(raw.get('provider') or 'gemini_omni') if raw.get('provider') in T2V_PROVIDERS else 'gemini_omni',
        visual_style=str(raw.get('visual_style') or 'cinematic') if raw.get('visual_style') in T2V_VISUAL_STYLES else 'cinematic',
        auto_merge=bool(raw.get('auto_merge', True)),
        add_narration=bool(raw.get('add_narration', False)),
        source_url=str(raw.get('source_url') or ''),
        source_title=str(raw.get('source_title') or ''),
        scenes=scenes,
    )


_VTT_TIMESTAMP_RE = re.compile(r'^\s*\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}\s*-->')
_HTML_TAG_RE = re.compile(r'<[^>]+>')


def _parse_subtitle_file(path: Path) -> str:
    """Cleanly extract readable, deduplicated transcript text from a .vtt or .srt file."""
    text = path.read_text(encoding='utf-8', errors='replace').lstrip('\ufeff')
    lines_out: list[str] = []
    last_clean = ''
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.upper().startswith(('WEBVTT', 'KIND:', 'LANGUAGE:', 'NOTE')):
            continue
        if line.isdigit() or _VTT_TIMESTAMP_RE.match(line):
            continue
        cleaned = _HTML_TAG_RE.sub('', line)
        cleaned = cleaned.replace('&nbsp;', ' ').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>')
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        if not cleaned or cleaned == last_clean:
            continue
        # YouTube auto-captions repeat the previous line as a prefix of the next cue.
        if last_clean and cleaned.startswith(last_clean) and len(cleaned) > len(last_clean):
            tail = cleaned[len(last_clean):].strip()
            if tail:
                lines_out.append(tail)
                last_clean = cleaned
            continue
        lines_out.append(cleaned)
        last_clean = cleaned
    return '\n'.join(lines_out)


def _run_subprocess_checked(args: list[str], *, env: dict[str, str], stop: Event | None, timeout: int = 300) -> tuple[int, str]:
    no_win = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    chunks: list[bytes] = []
    with subprocess.Popen(
        [str(a) for a in args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
        creationflags=no_win,
    ) as proc:
        def _drain():
            stream = proc.stdout
            if stream is None:
                return
            try:
                for block in iter(lambda: stream.read(4096), b''):
                    chunks.append(block)
            except OSError:
                pass

        reader = threading.Thread(target=_drain, daemon=True)
        reader.start()
        deadline = time.monotonic() + timeout
        try:
            while proc.poll() is None:
                if stop and stop.is_set():
                    proc.terminate()
                    try:
                        proc.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
                    raise Cancelled('Đã yêu cầu dừng.')
                if time.monotonic() >= deadline:
                    proc.kill()
                    proc.wait()
                    raise RuntimeError(f'Tiến trình {Path(str(args[0])).name} quá thời gian chờ ({timeout}s).')
                time.sleep(0.15)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            reader.join(timeout=2)
        rc = proc.returncode or 0
    return rc, b''.join(chunks).decode('utf-8', errors='replace')


def extract_script_from_source(
    source: str,
    *,
    cookies_file: Path | None = None,
    whisper_model: str = 'small',
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
) -> tuple[str, str]:
    """Read a YouTube/video link (or local video file) and return (title, transcript_text).

    For URLs, tries fast YouTube subtitle/auto-caption extraction via yt-dlp first (~3s).
    Falls back automatically to downloading audio + local faster-whisper transcription.
    """
    cleaned = extract_source(source)
    if not cleaned:
        raise ValueError('Hãy dán link YouTube / video hoặc chọn tệp video trên máy.')
    ffmpeg = tool('ffmpeg')
    env = _strip_secret_env(dict(os.environ))
    env['PATH'] = str(Path(ffmpeg).parent) + os.pathsep + env.get('PATH', '')
    env['PYTHONIOENCODING'] = 'utf-8'
    env['PYTHONUTF8'] = '1'

    parsed = urllib.parse.urlparse(cleaned)
    is_url = parsed.scheme in ('http', 'https')

    with tempfile.TemporaryDirectory(prefix='DoRa-script-') as tmp:
        work = Path(tmp)
        title = ''
        audio_source: Path | None = None

        if is_url:
            if log:
                log('yt-dlp · Đang lấy tiêu đề và phụ đề kịch bản từ link…')
            base_ytdlp = [
                python_cli(), '-m', 'yt_dlp', '--ignore-config', '--no-playlist', '--no-mtime',
                '--socket-timeout', '30', '--retries', '3',
                '--ffmpeg-location', str(Path(ffmpeg).parent),
            ]
            for rt in ('deno', 'node'):
                rt_path = optional_tool(rt)
                if rt_path:
                    base_ytdlp.extend(['--js-runtimes', f'{rt}:{rt_path}'])
                    break
            if cookies_file:
                ck = Path(cookies_file).expanduser().resolve()
                if ck.is_file():
                    base_ytdlp.extend(['--cookies', str(ck)])

            sub_args = [
                *base_ytdlp,
                '--skip-download', '--write-info-json', '--write-subs', '--write-auto-subs',
                '--sub-langs', 'vi,vi.*,en,en.*,zh-Hans,zh-Hant,zh-CN,zh-TW,zh,zh.*,ja,ko',
                '--sub-format', 'vtt/srt/best',
                '-o', str(work / 'src.%(ext)s'), '--', cleaned,
            ]
            code, out = _run_subprocess_checked(sub_args, env=env, stop=stop, timeout=90)
            info_path = work / 'src.info.json'
            if info_path.is_file():
                try:
                    meta = json.loads(info_path.read_text(encoding='utf-8'))
                    if isinstance(meta, dict):
                        title = str(meta.get('title') or '').strip()[:240]
                except (OSError, ValueError):
                    pass

            # Pick best subtitle file prioritizing vi > en > zh > others
            sub_files = [p for p in work.glob('src.*') if p.suffix.lower() in ('.vtt', '.srt')]
            if sub_files:
                def _sub_rank(p: Path) -> tuple[int, int]:
                    name = p.name.lower()
                    for prio, prefix in enumerate(('.vi', '.en', '.zh-hans', '.zh-cn', '.zh')):
                        if prefix + '.' in name or prefix + '-' in name:
                            return (prio, -p.stat().st_size)
                    return (99, -p.stat().st_size)

                sub_files.sort(key=_sub_rank)
                transcript = _parse_subtitle_file(sub_files[0])
                if len(transcript.strip()) >= 25:
                    if log:
                        log(f'Đã đọc nhanh kịch bản từ phụ đề ({sub_files[0].name}, {len(transcript.splitlines())} dòng).')
                    return title or 'Video từ Link', transcript

            # No captions available -> download compact audio and run Whisper
            if log:
                log('Link chưa có sẵn phụ đề — đang tải âm thanh để Whisper nghe kịch bản…')
            dl_args = [
                *base_ytdlp,
                '-f', 'ba/b',
                '-o', str(work / 'audio.%(ext)s'), '--', cleaned,
            ]
            code2, out2 = _run_subprocess_checked(dl_args, env=env, stop=stop, timeout=240)
            audio_cands = [p for p in work.glob('audio.*') if p.suffix.lower() not in ('.json', '.part', '.ytdl')]
            if code2 != 0 or not audio_cands:
                tail = (out2 or out)[-1200:]
                raise RuntimeError(f'Không tải được kịch bản hoặc âm thanh từ link:\n{tail}')
            audio_source = audio_cands[0]
        else:
            local = Path(cleaned).expanduser().resolve()
            if not local.is_file():
                raise RuntimeError(f'Không tìm thấy tệp video: {local}')
            title = local.stem[:240]
            audio_source = local

        # Extract 16kHz mono WAV and transcribe with faster-whisper (auto language detection)
        wav = work / 'speech.wav'
        rc, ff_out = _run_subprocess_checked(
            [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
             '-i', str(audio_source), '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le', str(wav)],
            env=env, stop=stop, timeout=180,
        )
        if rc != 0 or not wav.is_file():
            raise RuntimeError(f'FFmpeg không trích được âm thanh từ nguồn: {ff_out[-800:]}')

        if log:
            log(f'Whisper ({whisper_model}) · Đang chuyển giọng nói thành kịch bản…')
        from faster_whisper import WhisperModel
        model_dir = _whisper_model_dir(whisper_model, log or (lambda *_: None), log or (lambda *_: None))
        threads = _whisper_cpu_threads()
        beam = 1 if whisper_model in ('tiny', 'base') else 2
        model = WhisperModel(
            _ct2_model_path(model_dir), device='cpu', compute_type='int8',
            cpu_threads=threads, local_files_only=True,
        )
        segments, info = model.transcribe(str(wav), task='transcribe', vad_filter=True, beam_size=beam)
        transcript_lines: list[str] = []
        for seg in segments:
            if stop and stop.is_set():
                raise Cancelled('Đã yêu cầu dừng.')
            txt = (seg.text or '').strip()
            if txt:
                transcript_lines.append(txt)
        transcript = '\n'.join(transcript_lines).strip()
        if not transcript:
            raise RuntimeError('Không nhận diện được lời thoại nào trong video.')
        lang_tag = getattr(info, 'language', '') or 'auto'
        if log:
            log(f'Whisper đã nghe xong kịch bản ({lang_tag}, {len(transcript_lines)} đoạn).')
        return title or 'Video kịch bản', transcript


def generate_storyboard_from_script(
    script_text: str,
    *,
    title: str = '',
    scene_count: str = 'Tự động',
    visual_style: str = 'cinematic',
    aspect_ratio: str = '16:9',
    target_duration: int = 6,
    llm_provider: str = 'gemini',
    llm_model: str = '',
    llm_base_url: str = '',
    llm_api_key: str = '',
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
) -> tuple[str, list[SceneCard]]:
    """Turn a raw video transcript into a consistent multi-scene visual storyboard using the configured LLM."""
    cleaned_script = (script_text or '').strip()
    if not cleaned_script:
        raise ValueError('Kịch bản đầu vào đang trống.')
    prov = (llm_provider or 'gemini').strip().lower()
    if prov == 'marian':
        raise RuntimeError(
            'Chức năng phân tích kịch bản chia cảnh cần bộ dịch AI (Gemini, Groq / OpenAI, hoặc Ollama Local) '
            'ở tab "Dịch & Lồng tiếng". Hãy chọn Gemini / Groq và nhập API key miễn phí.'
        )
    style_name, style_desc = T2V_VISUAL_STYLES.get(visual_style, T2V_VISUAL_STYLES['cinematic'])
    if str(scene_count).strip().isdigit():
        count_rule = f'Chia thành ĐÚNG {int(scene_count)} cảnh (SCENE 1 đến SCENE {int(scene_count)}).'
    else:
        count_rule = 'Tự chọn số cảnh hợp lý từ 5 đến 10 cảnh theo diễn biến nội dung (mỗi cảnh tương ứng 1 nhịp truyện rõ ràng).'

    sys_p = (
        'Bạn là đạo diễn hình ảnh (Storyboard Director) chuyên chuyển hóa kịch bản video thành chuỗi prompt tạo video AI điện ảnh.\n'
        f'Phong cách hình ảnh mục tiêu ({style_name}): {style_desc}\n'
        f'Tỷ lệ khung hình: {aspect_ratio}. Thời lượng mỗi cảnh gợi ý: {target_duration} giây.\n'
        'Quy tắc bắt buộc:\n'
        f'1. {count_rule}\n'
        '2. Viết mục "characters_description" bằng TIẾNG ANH súc tích mô tả ngoại hình, tuổi, trang phục, bối cảnh và phong cách hình ảnh '
        'cố định cho các nhân vật chính để giữ ĐỒNG NHẤT NHÂN VẬT xuyên suốt mọi cảnh.\n'
        '3. Mỗi cảnh gồm:\n'
        '   - "title": tiêu đề ngắn bằng tiếng Việt (ví dụ: "SCENE 1: Mở đầu tại khu rừng sương mù")\n'
        '   - "prompt": prompt tạo video chi tiết bằng TIẾNG ANH (gồm góc máy, chuyển động camera, hành động nhân vật, bối cảnh, ánh sáng, không khí, hiệu ứng âm thanh) — tuyệt đối không dùng chữ hiển thị thừa trên màn hình.\n'
        '   - "narration": lời thuyết minh / lời thoại ngắn gọn bằng TIẾNG VIỆT tự nhiên khớp nội dung kịch bản gốc cho cảnh đó.\n'
        f'   - "duration": số giây nguyên (mặc định {target_duration}).\n'
        '4. Chỉ xuất DUY NHẤT JSON hợp lệ theo cấu trúc:\n'
        '{"characters_description": "...", "scenes": [{"title": "SCENE 1: ...", "prompt": "...", "narration": "...", "duration": 6}]}'
    )
    usr_payload = {
        'video_title': (title or '')[:240],
        'aspect_ratio': aspect_ratio,
        'target_duration_sec': int(target_duration),
        'script': cleaned_script[:14000],
    }
    usr_p = (
        'Dựa vào kịch bản video sau, hãy xây dựng storyboard nhiều cảnh và trả về JSON:\n'
        + json.dumps(usr_payload, ensure_ascii=False)
    )
    ev = stop or Event()
    if log:
        log(f'AI Đạo diễn ({prov}) · Đang phân tích kịch bản và chia cảnh storyboard…')
    if prov == 'gemini':
        raw, used = _call_gemini(sys_p, usr_p, llm_model, llm_api_key, ev, log, thinking_level='low')
    elif prov == 'openai':
        raw, used = _call_openai_compat(sys_p, usr_p, llm_model, llm_base_url, llm_api_key, ev, log)
    elif prov == 'ollama':
        raw, used = _call_ollama(sys_p, usr_p, llm_model, llm_base_url, ev, log)
    else:
        raise RuntimeError(f'Bộ AI không được hỗ trợ để tạo storyboard: {prov}')

    text = _extract_json_text(raw)
    data = _loads_lenient_json(text)
    if not isinstance(data, dict):
        s_i, e_i = text.find('{'), text.rfind('}')
        if 0 <= s_i < e_i:
            data = _loads_lenient_json(text[s_i:e_i + 1])
    if not isinstance(data, dict) or not isinstance(data.get('scenes'), list):
        raise RuntimeError('AI không trả về danh sách cảnh storyboard hợp lệ. Hãy thử bấm lại.')

    characters = str(data.get('characters_description') or '').strip()
    scenes: list[SceneCard] = []
    for idx, item in enumerate(data['scenes'], 1):
        if not isinstance(item, dict):
            continue
        prompt = str(item.get('prompt') or '').strip()
        if not prompt:
            continue
        raw_title = str(item.get('title') or '').strip()
        if not _SCENE_HEADER_RE.match(raw_title):
            raw_title = f'SCENE {idx}: {raw_title}' if raw_title else f'SCENE {idx}'
        try:
            dur = max(3, min(15, int(item.get('duration', target_duration))))
        except (TypeError, ValueError):
            dur = int(target_duration)
        scenes.append(SceneCard(
            title=raw_title,
            prompt=prompt,
            narration=str(item.get('narration') or '').strip(),
            duration=dur,
        ))
    if not scenes:
        raise RuntimeError('AI không tạo được cảnh nào từ kịch bản này.')
    if log:
        log(f'AI ({used}) đã chia xong {len(scenes)} cảnh storyboard sẵn sàng tạo video!')
    return characters, scenes


def _download_binary(url: str, dest: Path, *, headers: dict[str, str] | None = None, stop: Event | None = None, timeout: int = 180) -> Path:
    req_headers = {'User-Agent': 'DoRaStudio/2.3', **(headers or {})}
    req = urllib.request.Request(url, headers=req_headers, method='GET')
    part = dest.with_suffix(dest.suffix + '.part')
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp, part.open('wb') as out:
            while True:
                if stop and stop.is_set():
                    raise Cancelled('Đã yêu cầu dừng.')
                chunk = resp.read(65536)
                if not chunk:
                    break
                out.write(chunk)
        if not part.is_file() or part.stat().st_size == 0:
            raise RuntimeError('Tệp tải về từ máy chủ AI bị rỗng.')
        part.replace(dest)
        return dest
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def _http_get_json(url: str, *, headers: dict[str, str] | None = None, stop: Event | None = None, timeout: int = 45) -> dict:
    if stop and stop.is_set():
        raise Cancelled('Đã yêu cầu dừng.')
    req = urllib.request.Request(
        url,
        headers={'Accept': 'application/json', 'User-Agent': 'DoRaStudio/2.3', **(headers or {})},
        method='GET',
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode('utf-8', errors='replace').lstrip('\ufeff')
        return json.loads(raw)
    except urllib.error.HTTPError as exc:
        detail = _extract_http_error_detail(exc)
        raise RuntimeError(f'Lỗi HTTP {exc.code}: {detail or exc.reason}') from exc
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        raise RuntimeError(f'Lỗi kết nối API: {exc}') from exc


def _extract_interaction_media(data: dict, media_type: str) -> tuple[str | None, bytes | None]:
    """Extract (uri, raw_bytes) of the requested media_type ('video' or 'image') from Gemini Interactions JSON."""
    steps = data.get('steps') if isinstance(data.get('steps'), list) else []
    outputs = data.get('outputs') if isinstance(data.get('outputs'), list) else []
    candidates: list[dict] = []
    for step in reversed(steps):
        if isinstance(step, dict) and isinstance(step.get('content'), list):
            candidates.extend(c for c in step['content'] if isinstance(c, dict))
    candidates.extend(c for c in outputs if isinstance(c, dict))
    for item in candidates:
        itype = str(item.get('type') or '').lower()
        mime = str(item.get('mime_type') or item.get('mimeType') or '').lower()
        if itype == media_type or mime.startswith(f'{media_type}/'):
            if isinstance(item.get('uri'), str) and item['uri'].strip():
                return item['uri'].strip(), None
            if isinstance(item.get('data'), str) and item['data'].strip():
                return None, base64.b64decode(item['data'])
    return None, None


def _generate_via_gemini_omni(
    prompt: str,
    dest_mp4: Path,
    *,
    model: str,
    api_key: str,
    aspect_ratio: str,
    duration: int,
    resolution: str,
    stop: Event,
    log: Callable[[str], None] | None = None,
) -> Path:
    key = api_key.strip()
    if not key:
        raise RuntimeError(
            'Chưa có Gemini API Key cho Gemini Omni 1.2. Dán key vào ô API Key (hoặc cấu hình ở tab Dịch & Lồng tiếng).'
        )
    chosen = (model or T2V_PROVIDER_DEFAULTS['gemini_omni']['model']).strip()
    dur = max(3, min(15, int(duration)))
    payload = {
        'model': chosen,
        'input': prompt,
        'response_format': {
            'type': 'video',
            'aspect_ratio': aspect_ratio if aspect_ratio in T2V_ASPECT_RATIOS else '16:9',
            'resolution': resolution if resolution in ('360p', '720p', '1080p', '4k') else '720p',
            'duration': f'{dur}s',
            'delivery': 'uri',
        },
    }
    url = 'https://generativelanguage.googleapis.com/v1beta/interactions'
    try:
        data = _http_post_json(url, payload, {'x-goog-api-key': key}, stop, timeout=240, max_retries=1, log=log)
    except Exception as exc:
        msg = str(exc)
        if '403' in msg or '429' in msg or 'billing' in msg.lower() or 'quota' in msg.lower():
            raise RuntimeError(
                f'Gemini Omni 1.2 từ chối yêu cầu ({msg}). Lưu ý: Gemini Omni 1.2 tạo video yêu cầu tài khoản Google AI Studio có bật thanh toán (~$0.07/giây). '
                'Nếu đang dùng gói miễn phí, hãy chuyển sang "Pollinations (Free)" để tạo video ảnh động AI miễn phí!'
            ) from exc
        raise

    uri, raw_bytes = _extract_interaction_media(data, 'video')
    if raw_bytes:
        dest_mp4.write_bytes(raw_bytes)
        return dest_mp4
    if not uri:
        # Poll interaction by ID if server returned an in-progress interaction object
        inter_id = data.get('id')
        status = str(data.get('status') or '').lower()
        if inter_id and status in ('in_progress', 'pending', 'running', 'queued'):
            poll_url = f'https://generativelanguage.googleapis.com/v1beta/interactions/{inter_id}'
            deadline = time.monotonic() + 360.0
            while time.monotonic() < deadline:
                if stop.wait(5.0):
                    raise Cancelled('Đã yêu cầu dừng.')
                polled = _http_get_json(poll_url, headers={'x-goog-api-key': key}, stop=stop)
                p_status = str(polled.get('status') or '').lower()
                if p_status in ('completed', 'succeeded', 'done'):
                    uri, raw_bytes = _extract_interaction_media(polled, 'video')
                    break
                if p_status in ('failed', 'cancelled', 'error'):
                    raise RuntimeError(f'Gemini Omni báo lỗi tạo video: {polled.get("error") or p_status}')
        if raw_bytes:
            dest_mp4.write_bytes(raw_bytes)
            return dest_mp4
    if not uri:
        raise RuntimeError('Gemini Omni không trả về tệp video đầu ra.')

    # Poll Files API until ACTIVE if this is a Google Files URI
    m_file = re.search(r'/files/([^/:?]+)', uri)
    if m_file:
        file_id = m_file.group(1)
        meta_url = f'https://generativelanguage.googleapis.com/v1beta/files/{file_id}'
        deadline = time.monotonic() + 180.0
        while time.monotonic() < deadline:
            f_info = _http_get_json(meta_url, headers={'x-goog-api-key': key}, stop=stop)
            state = str(f_info.get('state') or '').upper()
            if state == 'ACTIVE' or not state:
                break
            if state == 'FAILED':
                raise RuntimeError('Tệp video trên Gemini Files API xử lý thất bại.')
            if stop.wait(3.0):
                raise Cancelled('Đã yêu cầu dừng.')

    sep = '&' if '?' in uri else '?'
    dl_url = uri if ':download' in uri or 'alt=media' in uri else f'{uri}{sep}alt=media'
    return _download_binary(dl_url, dest_mp4, headers={'x-goog-api-key': key}, stop=stop)


def _find_video_url_in_json(obj) -> str | None:
    if isinstance(obj, dict):
        if isinstance(obj.get('video'), dict) and isinstance(obj['video'].get('url'), str):
            return obj['video']['url']
        if isinstance(obj.get('video_url'), str):
            return obj['video_url']
        if isinstance(obj.get('videos'), list):
            for entry in obj['videos']:
                found = _find_video_url_in_json(entry)
                if found:
                    return found
        if isinstance(obj.get('url'), str) and any(ext in obj['url'].lower() for ext in ('.mp4', '.mov', '.webm', 'video', 'fal.media')):
            return obj['url']
        for val in obj.values():
            found = _find_video_url_in_json(val)
            if found:
                return found
    elif isinstance(obj, list):
        for entry in obj:
            found = _find_video_url_in_json(entry)
            if found:
                return found
    return None


def _generate_via_fal(
    prompt: str,
    dest_mp4: Path,
    *,
    model: str,
    api_key: str,
    aspect_ratio: str,
    duration: int,
    stop: Event,
    log: Callable[[str], None] | None = None,
) -> Path:
    key = api_key.strip()
    if not key:
        raise RuntimeError('Chưa nhập API Key fal.ai. Tạo key tại fal.ai/dashboard/keys rồi dán vào ô API Key.')
    model_path = (model or T2V_PROVIDER_DEFAULTS['fal']['model']).strip().lstrip('/')
    url = f'https://queue.fal.run/{model_path}'
    headers = {'Authorization': f'Key {key}'}
    dur = max(3, min(15, int(duration)))
    payload = {
        'prompt': prompt,
        'aspect_ratio': aspect_ratio if aspect_ratio in T2V_ASPECT_RATIOS else '16:9',
        'duration': str(dur) if 'kling-video' in model_path else dur,
    }
    submitted = _http_post_json(url, payload, headers, stop, timeout=60, max_retries=1, log=log)
    direct = _find_video_url_in_json(submitted)
    if direct:
        return _download_binary(direct, dest_mp4, stop=stop)

    status_url = submitted.get('status_url')
    response_url = submitted.get('response_url')
    if not status_url or not response_url:
        raise RuntimeError(f'fal.ai trả về trạng thái không hợp lệ: {submitted}')

    deadline = time.monotonic() + 420.0
    while time.monotonic() < deadline:
        if stop.wait(4.0):
            raise Cancelled('Đã yêu cầu dừng.')
        st = _http_get_json(status_url, headers=headers, stop=stop)
        state = str(st.get('status') or '').upper()
        if state == 'COMPLETED':
            result = _http_get_json(response_url, headers=headers, stop=stop)
            video_url = _find_video_url_in_json(result)
            if not video_url:
                raise RuntimeError('fal.ai hoàn thành nhưng không tìm thấy liên kết video trong kết quả.')
            return _download_binary(video_url, dest_mp4, stop=stop)
        if state in ('FAILED', 'CANCELLED', 'ERROR'):
            raise RuntimeError(f'fal.ai báo lỗi tạo video: {st.get("error") or state}')
    raise RuntimeError('Hết thời gian chờ fal.ai tạo video.')


def _animate_image_to_mp4(
    image_path: Path,
    dest_mp4: Path,
    *,
    aspect_ratio: str,
    resolution: str,
    duration: int,
    motion_index: int = 0,
    hw_encode: bool = True,
    stop: Event | None = None,
) -> Path:
    """Turn a generated AI scene image into a smooth cinematic Ken Burns MP4 clip via FFmpeg."""
    ffmpeg = tool('ffmpeg')
    env = _strip_secret_env(dict(os.environ))
    env['PATH'] = str(Path(ffmpeg).parent) + os.pathsep + env.get('PATH', '')

    is_portrait = aspect_ratio == '9:16'
    if resolution == '1080p':
        tw, th = (1080, 1920) if is_portrait else (1920, 1080)
    else:
        tw, th = (720, 1280) if is_portrait else (1280, 720)

    fps = 24
    dur = max(3, min(15, int(duration)))
    frames = max(fps * 3, dur * fps)
    # 4 varied subtle Ken Burns camera motions so consecutive scenes feel dynamic and natural.
    variant = motion_index % 4
    if variant == 0:  # Smooth zoom-in toward center
        zp = f"zoompan=z='min(zoom+0.0012,1.14)':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={tw}x{th}:fps={fps}"
    elif variant == 1:  # Smooth zoom-out from slight close-up
        zp = f"zoompan=z='if(lte(on,1),1.14,max(1.0,zoom-0.0012))':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={tw}x{th}:fps={fps}"
    elif variant == 2:  # Gentle pan left -> right at slight zoom
        zp = f"zoompan=z='1.10':x='(iw-iw/zoom)*on/{frames}':y='ih/2-(ih/zoom/2)':d={frames}:s={tw}x{th}:fps={fps}"
    else:  # Gentle pan right -> left at slight zoom
        zp = f"zoompan=z='1.10':x='(iw-iw/zoom)*(1-on/{frames})':y='ih/2-(ih/zoom/2)':d={frames}:s={tw}x{th}:fps={fps}"

    vf = f"scale={tw * 2}:{th * 2}:force_original_aspect_ratio=increase,crop={tw * 2}:{th * 2},{zp},format=yuv420p"
    enc_label, enc_args = _detect_video_encoder(ffmpeg, env, allow_hw=hw_encode)
    base_cmd = [
        ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
        '-loop', '1', '-i', str(image_path),
        '-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=44100',
        '-vf', vf, '-t', str(dur), '-shortest',
    ]
    post = ['-c:a', 'aac', '-b:a', '128k', '-movflags', '+faststart', str(dest_mp4)]
    rc, out = _run_subprocess_checked([*base_cmd, *enc_args, *post], env=env, stop=stop, timeout=180)
    if rc != 0 and enc_label != _CPU_VIDEO_ENCODER[0]:
        rc, out = _run_subprocess_checked([*base_cmd, *_CPU_VIDEO_ENCODER[1], *post], env=env, stop=stop, timeout=180)
    if rc != 0 or not dest_mp4.is_file() or dest_mp4.stat().st_size == 0:
        raise RuntimeError(f'FFmpeg không dựng được chuyển động cho cảnh: {out[-600:]}')
    return dest_mp4


def _generate_via_gemini_storyboard(
    prompt: str,
    dest_mp4: Path,
    *,
    model: str,
    api_key: str,
    aspect_ratio: str,
    duration: int,
    resolution: str,
    motion_index: int,
    hw_encode: bool,
    stop: Event,
    log: Callable[[str], None] | None = None,
) -> Path:
    key = api_key.strip()
    if not key:
        raise RuntimeError('Chưa có Gemini API Key cho Nano Banana 3.')
    chosen = (model or T2V_PROVIDER_DEFAULTS['gemini_storyboard']['model']).strip()
    payload = {
        'model': chosen,
        'input': prompt,
        'response_format': {
            'type': 'image',
            'aspect_ratio': aspect_ratio if aspect_ratio in T2V_ASPECT_RATIOS else '16:9',
        },
    }
    url = 'https://generativelanguage.googleapis.com/v1beta/interactions'
    data = _http_post_json(url, payload, {'x-goog-api-key': key}, stop, timeout=120, max_retries=1, log=log)
    uri, raw_bytes = _extract_interaction_media(data, 'image')
    img_path = dest_mp4.with_suffix('.scene.png')
    try:
        if raw_bytes:
            img_path.write_bytes(raw_bytes)
        elif uri:
            sep = '&' if '?' in uri else '?'
            dl_url = uri if ':download' in uri or 'alt=media' in uri else f'{uri}{sep}alt=media'
            _download_binary(dl_url, img_path, headers={'x-goog-api-key': key}, stop=stop)
        else:
            raise RuntimeError('Nano Banana không trả về hình ảnh đầu ra.')
        return _animate_image_to_mp4(
            img_path, dest_mp4, aspect_ratio=aspect_ratio, resolution=resolution,
            duration=duration, motion_index=motion_index, hw_encode=hw_encode, stop=stop,
        )
    finally:
        img_path.unlink(missing_ok=True)


def _generate_via_pollinations(
    prompt: str,
    dest_mp4: Path,
    *,
    model: str,
    api_key: str,
    aspect_ratio: str,
    duration: int,
    resolution: str,
    motion_index: int,
    hw_encode: bool,
    stop: Event,
    log: Callable[[str], None] | None = None,
) -> Path:
    w, h = (768, 1344) if aspect_ratio == '9:16' else (1344, 768)
    chosen = (model or 'flux').strip()
    encoded = urllib.parse.quote(prompt[:900], safe='')
    key = api_key.strip()
    seed = 1000 + motion_index * 37
    if key:
        url = f'https://gen.pollinations.ai/image/{encoded}?model={urllib.parse.quote(chosen)}&width={w}&height={h}&seed={seed}&nologo=true'
        headers = {'Authorization': f'Bearer {key}'}
    else:
        url = f'https://image.pollinations.ai/prompt/{encoded}?model={urllib.parse.quote(chosen)}&width={w}&height={h}&seed={seed}&nologo=true'
        headers = {}

    img_path = dest_mp4.with_suffix('.pollinations.jpg')
    last_exc: Exception | None = None
    try:
        for attempt in range(3):
            if stop.is_set():
                raise Cancelled('Đã yêu cầu dừng.')
            try:
                _download_binary(url, img_path, headers=headers, stop=stop, timeout=90)
                if img_path.is_file() and img_path.stat().st_size > 1024:
                    break
            except urllib.error.HTTPError as exc:
                last_exc = exc
                if exc.code in (402, 429, 500, 502, 503, 504) and attempt < 2:
                    wait_s = 12.0 * (attempt + 1) if exc.code in (402, 429) else 4.0 * (attempt + 1)
                    if log:
                        log(f'Pollinations tạm giới hạn miễn phí (HTTP {exc.code}), đợi {int(wait_s)}s rồi thử lại…')
                    if stop.wait(wait_s):
                        raise Cancelled('Đã yêu cầu dừng.')
                    continue
                raise RuntimeError(f'Pollinations trả về lỗi HTTP {exc.code}. Nếu dùng nhiều cảnh liên tục hãy lấy API key miễn phí tại pollinations.ai.') from exc
            except Exception as exc:
                last_exc = exc
                if attempt < 2:
                    if stop.wait(4.0):
                        raise Cancelled('Đã yêu cầu dừng.')
                    continue
                raise
        if not img_path.is_file() or img_path.stat().st_size <= 1024:
            raise RuntimeError(f'Pollinations không tạo được ảnh hợp lệ ({last_exc}).')
        return _animate_image_to_mp4(
            img_path, dest_mp4, aspect_ratio=aspect_ratio, resolution=resolution,
            duration=duration, motion_index=motion_index, hw_encode=hw_encode, stop=stop,
        )
    finally:
        img_path.unlink(missing_ok=True)


def _clip_has_audio(ffprobe: str, clip: Path, env: dict[str, str]) -> bool:
    no_win = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    probe = subprocess.run(
        [ffprobe, '-v', 'error', '-show_streams', '-select_streams', 'a', '-of', 'json', str(clip)],
        capture_output=True, text=True, timeout=30, creationflags=no_win, env=env,
    )
    if probe.returncode != 0:
        return False
    try:
        return bool(json.loads(probe.stdout).get('streams'))
    except ValueError:
        return False


def _overlay_narration_on_clip(
    clip_mp4: Path,
    narration: str,
    *,
    tts_opts: dict | None,
    stop: Event,
    log: Callable[[str], None] | None = None,
) -> Path:
    text = (narration or '').strip()
    if not text or not tts_opts:
        return clip_mp4
    wav_path = clip_mp4.with_suffix('.narr.wav')
    out_mp4 = clip_mp4.with_suffix('.narr.mp4')
    ffmpeg = tool('ffmpeg')
    ffprobe = tool('ffprobe')
    env = _strip_secret_env(dict(os.environ))
    env['PATH'] = str(Path(ffmpeg).parent) + os.pathsep + env.get('PATH', '')
    try:
        prov = tts_opts.get('tts_provider', 'piper')
        speed = float(tts_opts.get('voice_speed', 1.0))
        if prov == 'piper':
            voice_obj = load_voice(tts_opts.get('voice', ''), int(tts_opts.get('speaker_id', 0)), log or (lambda *_: None))
            frames = synthesize_voice(voice_obj, int(tts_opts.get('speaker_id', 0)), text, wav_path, speed=speed)
        else:
            frames = synthesize_online_voice(
                prov,
                tts_opts.get('tts_voice', ''),
                text,
                wav_path,
                speed=speed,
                pitch=int(tts_opts.get('tts_pitch', 0)),
                api_key=str(tts_opts.get('tts_api_key', '')),
                stop=stop,
                log=log,
                allow_skip=True,
            )
        if not frames or not wav_path.is_file():
            return clip_mp4
        if _clip_has_audio(ffprobe, clip_mp4, env):
            cmd = [
                ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                '-i', str(clip_mp4), '-i', str(wav_path),
                '-filter_complex',
                '[0:a]volume=0.25[bg];[1:a]aformat=sample_rates=44100:channel_layouts=stereo,volume=1.0[vo];'
                '[bg][vo]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]',
                '-map', '0:v:0', '-map', '[a]',
                '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart',
                str(out_mp4),
            ]
        else:
            cmd = [
                ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                '-i', str(clip_mp4), '-i', str(wav_path),
                '-filter_complex', '[1:a]aformat=sample_rates=44100:channel_layouts=stereo,apad[a]',
                '-map', '0:v:0', '-map', '[a]', '-shortest',
                '-c:v', 'copy', '-c:a', 'aac', '-b:a', '192k', '-movflags', '+faststart',
                str(out_mp4),
            ]
        rc, _ = _run_subprocess_checked(cmd, env=env, stop=stop, timeout=120)
        if rc == 0 and out_mp4.is_file() and out_mp4.stat().st_size > 0:
            out_mp4.replace(clip_mp4)
        return clip_mp4
    finally:
        wav_path.unlink(missing_ok=True)
        out_mp4.unlink(missing_ok=True)


def generate_scene_video(
    card: SceneCard,
    dest_mp4: Path,
    *,
    provider: str,
    model: str = '',
    api_key: str = '',
    characters: str = '',
    prefix: str = '',
    aspect_ratio: str = '16:9',
    duration: int | None = None,
    resolution: str = '720p',
    motion_index: int = 0,
    hw_encode: bool = True,
    add_narration: bool = False,
    tts_opts: dict | None = None,
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
) -> Path:
    """Generate a single scene MP4 clip via the selected official API provider."""
    ev = stop or Event()
    if ev.is_set():
        raise Cancelled('Đã yêu cầu dừng.')
    full_prompt = compose_scene_prompt(card, characters=characters, prefix=prefix)
    if not full_prompt:
        raise ValueError('Prompt cảnh đang trống.')
    dest_mp4 = Path(dest_mp4)
    dest_mp4.parent.mkdir(parents=True, exist_ok=True)
    dur = int(duration if duration is not None else card.duration)

    if provider == 'gemini_omni':
        out = _generate_via_gemini_omni(
            full_prompt, dest_mp4, model=model, api_key=api_key,
            aspect_ratio=aspect_ratio, duration=dur, resolution=resolution, stop=ev, log=log,
        )
    elif provider == 'fal':
        out = _generate_via_fal(
            full_prompt, dest_mp4, model=model, api_key=api_key,
            aspect_ratio=aspect_ratio, duration=dur, stop=ev, log=log,
        )
    elif provider == 'gemini_storyboard':
        out = _generate_via_gemini_storyboard(
            full_prompt, dest_mp4, model=model, api_key=api_key,
            aspect_ratio=aspect_ratio, duration=dur, resolution=resolution,
            motion_index=motion_index, hw_encode=hw_encode, stop=ev, log=log,
        )
    elif provider == 'pollinations':
        out = _generate_via_pollinations(
            full_prompt, dest_mp4, model=model, api_key=api_key,
            aspect_ratio=aspect_ratio, duration=dur, resolution=resolution,
            motion_index=motion_index, hw_encode=hw_encode, stop=ev, log=log,
        )
    else:
        raise ValueError(f'Bộ tạo video không được hỗ trợ: {provider}')

    if add_narration and card.narration.strip():
        _overlay_narration_on_clip(out, card.narration, tts_opts=tts_opts, stop=ev, log=log)
    return out


def merge_scene_videos(
    clip_paths: list[Path],
    output_mp4: Path,
    *,
    aspect_ratio: str = '16:9',
    resolution: str = '720p',
    hw_encode: bool = True,
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
) -> Path:
    """Normalize and seamlessly concatenate all generated scene MP4 clips into one final video."""
    valid = [Path(p) for p in clip_paths if p and Path(p).is_file() and Path(p).stat().st_size > 0]
    if not valid:
        raise ValueError('Chưa có video cảnh nào hoàn thành để ghép.')
    output_mp4 = Path(output_mp4)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    if len(valid) == 1:
        shutil.copy2(valid[0], output_mp4)
        return output_mp4

    ffmpeg = tool('ffmpeg')
    ffprobe = tool('ffprobe')
    env = _strip_secret_env(dict(os.environ))
    env['PATH'] = str(Path(ffmpeg).parent) + os.pathsep + env.get('PATH', '')

    is_portrait = aspect_ratio == '9:16'
    if resolution == '1080p':
        tw, th = (1080, 1920) if is_portrait else (1920, 1080)
    else:
        tw, th = (720, 1280) if is_portrait else (1280, 720)

    enc_label, enc_args = _detect_video_encoder(ffmpeg, env, allow_hw=hw_encode)
    if log:
        log(f'FFmpeg · Đang chuẩn hóa và ghép {len(valid)} cảnh thành video hoàn chỉnh ({tw}×{th})…')

    def _build_norm_cmd(clip: Path, norm_path: Path, has_audio: bool, v_enc: list[str]) -> list[str]:
        if has_audio:
            return [
                ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                '-i', str(clip), '-vf', vf,
                '-map', '0:v:0', '-map', '0:a:0',
                *v_enc, '-c:a', 'aac', '-ar', '44100', '-ac', '2', '-b:a', '192k',
                str(norm_path),
            ]
        return [
            ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
            '-i', str(clip),
            '-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=44100',
            '-vf', vf, '-map', '0:v:0', '-map', '1:a:0', '-shortest',
            *v_enc, '-c:a', 'aac', '-ar', '44100', '-ac', '2', '-b:a', '192k',
            str(norm_path),
        ]

    with tempfile.TemporaryDirectory(prefix='DoRa-merge-') as tmp:
        tmp_dir = Path(tmp)
        norm_files: list[Path] = []
        vf = f'scale={tw}:{th}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps=24,format=yuv420p'

        for idx, clip in enumerate(valid, 1):
            if stop and stop.is_set():
                raise Cancelled('Đã yêu cầu dừng.')
            has_audio = _clip_has_audio(ffprobe, clip, env)
            norm_path = tmp_dir / f'clip_{idx:03d}.mp4'
            cmd = _build_norm_cmd(clip, norm_path, has_audio, enc_args)
            rc, out = _run_subprocess_checked(cmd, env=env, stop=stop, timeout=180)
            if rc != 0 and enc_label != _CPU_VIDEO_ENCODER[0]:
                enc_label, enc_args = _CPU_VIDEO_ENCODER[0], list(_CPU_VIDEO_ENCODER[1])
                cmd = _build_norm_cmd(clip, norm_path, has_audio, enc_args)
                rc, out = _run_subprocess_checked(cmd, env=env, stop=stop, timeout=180)
            if rc != 0 or not norm_path.is_file():
                raise RuntimeError(f'Không chuẩn hóa được cảnh #{idx} để ghép: {out[-500:]}')
            norm_files.append(norm_path)

        concat_list = tmp_dir / 'concat.txt'
        concat_lines = ["file '" + str(p).replace("'", "'\\''") + "'" for p in norm_files]
        concat_list.write_text('\n'.join(concat_lines), encoding='utf-8')

        staged = output_mp4.with_suffix('.merging.mp4')
        try:
            rc, out = _run_subprocess_checked(
                [
                    ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                    '-f', 'concat', '-safe', '0', '-i', str(concat_list),
                    '-c', 'copy', '-movflags', '+faststart', str(staged),
                ],
                env=env, stop=stop, timeout=180,
            )
            if rc != 0 or not staged.is_file() or staged.stat().st_size == 0:
                raise RuntimeError(f'FFmpeg không ghép được video: {out[-500:]}')
            staged.replace(output_mp4)
        finally:
            staged.unlink(missing_ok=True)
    if log:
        log(f'Đã ghép hoàn chỉnh {len(valid)} cảnh → {output_mp4}')
    return output_mp4
