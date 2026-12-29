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
import wave
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import Callable

import pipeline as _pl
from pipeline import (
    Cancelled,
    Segment,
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
    _subtitle_style,
    _whisper_cpu_threads,
    _whisper_model_dir,
    _ct2_model_path,
    extract_source,
    format_ytdlp_error,
    close_vieneu_voice,
    load_vieneu_voice,
    load_voice,
    normalize_vieneu_mode,
    optional_tool,
    python_cli,
    synthesize_online_voice,
    synthesize_vieneu_voice,
    synthesize_voice,
    tool,
    write_srt,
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
        'Live-action 35mm cinema motion picture, continuous fluid subject movement, dynamic handheld and dolly camera choreography, natural atmospheric lighting, authentic human micro-expressions, lifelike physics, 24fps organic film grain.',
    ),
    'anime3d': (
        'Hoạt hình 3D',
        'High-end 3D CGI cinema animation (Pixar / Donghua film quality), fluid expressive character acting and lip-sync, dynamic tracking camera, rich volumetric lighting, moving hair/cloth/particles, 24fps theatrical motion.',
    ),
    'anime2d': (
        'Anime 2D',
        'High-budget theatrical 2D anime animation, fluid hand-drawn character motion and facial expressions, sweeping dynamic cinematography, drifting clouds and volumetric sunbeams, vibrant cel-shading.',
    ),
    'documentary': (
        'Tài liệu / Review',
        'Dynamic cinematic documentary live footage, real subjects in continuous motion, steady dolly/tracking camera moves, crisp natural lighting, authentic ambient sound and movement.',
    ),
}
T2V_ASPECT_RATIOS = ('16:9', '9:16')
T2V_DURATIONS = (4, 6, 8, 10, 15, 20, 30)
T2V_RESOLUTIONS = ('720p', '1080p')
T2V_SCENE_COUNTS = ('Tự động', '4', '6', '8', '10', '12', '16', '20')
T2V_WEB_SITES = (
    ('muse', '🌐 Mở muse.ai', 'https://muse.ai'),
    ('flow', '🌐 Google Flow', 'https://labs.google/fx/tools/flow'),
    ('pixverse', '🌐 PixVerse', 'https://app.pixverse.ai'),
)
VIDEO_FILE_EXTS = frozenset({'.mp4', '.mov', '.mkv', '.webm', '.m4v', '.avi'})

SAMPLE_PROMPT_TEMPLATE = """[CHARACTERS Description]
Puppy: Cheerful 3-month-old golden retriever puppy with fluffy warm golden fur, expressive dark eyes, wearing a red cotton bandana.
Environment & Era: Warm sunlit modern wooden family home and lush neighborhood morning park, crisp golden sunrise light.
Narrator Voice: Warm gentle Northern Vietnamese female storyteller voice, natural unhurried cadence, bright friendly tone.
Visual style: Live-action 35mm cinema motion footage, natural golden daylight, soft organic depth of field, authentic 24fps film grain.
[END CHARACTERS Description]

SCENE 1: Nắng sớm bên cửa sổ
1. Scene Context: Opening morning scene introducing the puppy waking up with joyful curiosity beside a bright window, establishing warm family atmosphere.
2. Visual Style: Live-action 35mm cinema motion footage, warm morning sunlight, soft natural bokeh, 24fps organic film texture.
3. Character & Environment Consistency: Puppy (3-month-old golden retriever puppy with fluffy golden fur, dark eyes, red cotton bandana) on polished oak planks inside a cozy wooden living room beside a tall sunlit window with fluttering sheer linen curtains.
4. Timed Visual & Audio Timeline:
- [0.0s-3.0s] Golden morning dust motes drift through beams from the tall sunlit window as the puppy stretches its front paws forward, yawns widely, and shakes its fluffy ears; off-screen narrator begins: "Một buổi sáng nắng nhẹ," while soft paw stretches creak faintly on oak planks.
- [3.0s-6.0s] The puppy rises onto all fours, tilts its head curiously toward the doorway, tail wagging steadily against the wood floor; narrator continues warmly: "chú cún nhỏ thức dậy đầy hào hứng" with morning birdsong outside.
- [6.0s-8.0s] The puppy trots eagerly toward the open doorway as morning breeze flutters its red bandana and light shifts across its fur; narrator finishes gently: "bên khung cửa sổ."
5. Subject & Environmental Motion: Subject starts curled on warm floorboards, stretches, shakes ears, rises, wags tail, and trots forward with natural paw weight and gravity; dust motes drift slowly in sunbeams while sheer curtains ripple gently in the breeze.
6. Camera Direction: Single continuous shot; eye-level slow dolly-in starting medium-wide and gliding smoothly down to puppy eye-level while gently tracking right as it trots toward the doorway, creating natural foreground-to-background parallax.
7. Voice & Sound Direction: Off-screen warm Northern Vietnamese narrator voice-over, natural 2.3 words/sec cadence, soft upbeat emphasis on "đầy hào hứng" (puppy keeps mouth natural with no human lip movement): "Một buổi sáng nắng nhẹ, chú cún nhỏ thức dậy đầy hào hứng bên khung cửa sổ." Synced Foley SFX: soft paws tapping on hardwood at 3.5s and 6.2s, gentle morning birdsong, faint sheer curtains rustling, subtle airy acoustic guitar undertone never overpowering voice.
8. Continuity & Transition: Puppy exits frame right heading toward the sunlit open doorway, bridging seamlessly via motion match into the outdoor park lawn in Scene 2.
9. Negative Constraints: No static image, no slideshow, no Ken Burns fake zoom/pan, no frozen frames, no jittery or warped fur/limbs, no flickering sunlight, no human lip-sync on the puppy, no on-screen text, captions, or watermarks.
10. Technical Specifications: Duration: 8s; Aspect ratio: 16:9; Single continuous shot; 24fps cinematic live-action video with native Vietnamese voice-over and synced ambient SFX.
VOICE: Một buổi sáng nắng nhẹ, chú cún nhỏ thức dậy đầy hào hứng bên khung cửa sổ.
AUDIO: Thuyết minh ngoài khung hình (giọng nữ miền Bắc ấm áp, nhấn nhẹ "đầy hào hứng") · SFX: chân cún trên sàn gỗ, chim hót, rèm khẽ lay.

SCENE 2: Chạy trên thảm cỏ xanh
1. Scene Context: Energetic outdoor sequence showing the puppy's joyful freedom running across a dewy morning park lawn.
2. Visual Style: Live-action 35mm cinema motion footage, crisp golden sunrise backlighting, dew sparkles, vibrant natural greens, 24fps film motion.
3. Character & Environment Consistency: Same golden retriever puppy wearing the same red cotton bandana on a wide sunlit green park lawn framed by swaying trees under morning sunlight.
4. Timed Visual & Audio Timeline:
- [0.0s-4.0s] The puppy bursts from left to right across dewy grass, paws kicking up fine shimmering water droplets, ears bouncing rhythmically; narrator says energetically: "Ra ngoài công viên, chú chạy tung tăng" accompanied by rapid soft pawsteps on wet grass.
- [4.0s-8.0s] The puppy leaps lightly over a small fallen twig, lands smoothly with elastic bounce, tongue out joyfully as golden sunlight flares through swaying branches; narrator concludes: "trên bãi cỏ xanh mướt."
5. Subject & Environmental Motion: Continuous bounding run with realistic paw impact, bouncing ears, fluttering red bandana, and elastic leap over a twig; blades of grass bend under paws, dew droplets scatter with gravity, and park canopy leaves sway in morning wind.
6. Camera Direction: Single continuous shot; low-angle tracking shot moving smoothly parallel to the puppy at grass level, then curving gently forward to frame its front leap with lively depth parallax.
7. Voice & Sound Direction: Same warm Northern Vietnamese narrator voice-over, lively cheerful pacing with bright inflection on "tung tăng": "Ra ngoài công viên, chú chạy tung tăng trên bãi cỏ xanh mướt." Synced Foley SFX: quick pawsteps on damp grass, tiny water splashes, playful panting, rustling leaves, warm outdoor morning ambience.
8. Continuity & Transition: Puppy slows into a playful trot toward a sunlit patch of wildflowers on the right, leading naturally into the close-up discovery in Scene 3.
9. Negative Constraints: No static frame, no slideshow, no distorted extra legs, no rubbery physics, no flickering foliage, no unintended character cuts, no on-screen text or subtitles.
10. Technical Specifications: Duration: 8s; Aspect ratio: 16:9; Single continuous shot; 24fps live-action video with native Vietnamese voice-over and synced Foley SFX.
VOICE: Ra ngoài công viên, chú chạy tung tăng trên bãi cỏ xanh mướt.
AUDIO: Thuyết minh ngoài khung hình (nhịp tươi vui hào hứng, nhấn "tung tăng") · SFX: tiếng chân trên cỏ ướt, hơi thở vui, lá cây xào xạc.

SCENE 3: Khám phá bông hoa vàng
1. Scene Context: Intimate closing beat capturing the puppy's gentle wonder discovering a butterfly on a yellow wildflower.
2. Visual Style: Live-action 35mm cinema motion footage, soft golden backlight bokeh, shallow organic depth of field, tender 24fps film motion.
3. Character & Environment Consistency: Same golden retriever puppy with red cotton bandana kneeling amid dewy park grass next to a swaying yellow dandelion and a small white butterfly.
4. Timed Visual & Audio Timeline:
- [0.0s-4.0s] The puppy slows to a gentle halt, lowers its wet black nose toward a trembling yellow dandelion, whiskers twitching and eyes narrowing in curiosity; narrator speaks softly with a curious pause: "Bỗng nhiên... chú dừng lại tò mò" over faint sniffing breath.
- [4.0s-8.0s] A white butterfly flutters smoothly into frame, lands briefly on the dandelion petal, then lifts off into golden bokeh as the puppy tilts its head upward tracking its flight; narrator finishes tenderly: "ngắm nhìn một chú bướm nhỏ đậu trên cành hoa."
5. Subject & Environmental Motion: Puppy transitions smoothly from slow approach to poised stillness with subtle chest breathing, whisker twitches, and expressive head tilt; dandelion stem bends under the butterfly's delicate landing and springs back gently as it flies away in soft breeze.
6. Camera Direction: Single continuous shot; intimate handheld close-up gliding gently inward as the puppy sniffs, then executing a smooth subtle tilt-up following the butterfly's flight with natural rack-focus shift.
7. Voice & Sound Direction: Same warm Northern Vietnamese narrator voice-over, gentle whimsical delivery with a clear 0.4s pause after "Bỗng nhiên": "Bỗng nhiên... chú dừng lại tò mò ngắm nhìn một chú bướm nhỏ đậu trên cành hoa." Synced Foley SFX: quiet sniffing at 2.2s, soft breeze through grass, gentle acoustic chime fading warmly.
8. Continuity & Transition: Soft sunlit hold on the puppy gazing upward into glowing morning bokeh for a calm, satisfying fade-out.
9. Negative Constraints: No static photo, no frozen butterfly, no distorted snout or eyes, no abrupt jump cuts, no artificial zoom on a still image, no on-screen text or watermarks.
10. Technical Specifications: Duration: 8s; Aspect ratio: 16:9; Single continuous shot; 24fps live-action video with native Vietnamese voice-over and synced ambient SFX.
VOICE: Bỗng nhiên, chú dừng lại tò mò ngắm nhìn một chú bướm nhỏ đậu trên cành hoa.
AUDIO: Thuyết minh ngoài khung hình (nhẹ nhàng tò mò, ngắt nghỉ sau "Bỗng nhiên") · SFX: tiếng khịt mũi nhẹ, gió thoảng.
"""

T2V_GUIDE_TEXT = """HƯỚNG DẪN SỬ DỤNG — CHUẨN PROMPT ĐẠO DIỄN 10 MỤC CHO MUSE.AI / GOOGLE FLOW (0 ĐỒNG)

Mọi prompt do DoRa Studio tạo ra đều áp dụng mặc định tiêu chuẩn Đạo diễn điện ảnh 10 mục:
  1. Scene Context · 2. Visual Style · 3. Character & Environment Consistency
  4. Timed Visual & Audio Timeline · 5. Subject & Environmental Motion · 6. Camera Direction
  7. Voice & Sound Direction · 8. Continuity & Transition · 9. Negative Constraints · 10. Technical Specifications

Quy trình chuẩn (an toàn tài khoản 100%, không cần chia sẻ mật khẩu/cookie):

BƯỚC 1 · Chuẩn bị AI Đạo diễn (chỉ làm 1 lần)
• Vào mục "AI & Xuất Video → Bộ dịch AI", chọn Google Gemini (miễn phí) hoặc Groq và dán API Key.
• Với link YouTube bị hạn chế tải cục bộ, DoRa tự dùng Gemini đọc trực tiếp link YouTube không cần cookies.

BƯỚC 2 · Dán link YouTube → AI biên đạo 10 mục & tự kiểm định chất lượng
• Vào mục "Text → Video AI", chọn chế độ âm thanh ngay trên thanh công cụ:
  - 🎙 Muse tạo giọng & SFX (Khuyên dùng): Giữ nguyên văn thoại/thuyết minh tiếng Việt, phân biệt rõ nhân vật thoại trực tiếp (khớp khẩu hình) vs thuyết minh ngoài khung hình (nhân vật không mấp máy môi), đồng bộ SFX theo đúng giây hành động. Khi ghép MP4 giữ 100% âm gốc Muse!
  - 🔊 DoRa lồng tiếng: Prompt giữ đủ 10 mục chuyển động điện ảnh + SFX nền (tắt thoại trong clip) để DoRa lồng giọng từ Phòng Giọng nói.
• Chọn Thời lượng mỗi cảnh (khuyên dùng 8s ★ hoặc 10s ★ cho Single continuous shot mượt nhất).
• Bấm "✦ Chia cảnh AI" — DoRa tự kiểm định 11 tiêu chí (nhịp đọc tiếng Việt, 4 lớp chuyển động, chống ảnh tĩnh, nhất quán nhân vật & chuyển cảnh) và hiển thị huy hiệu điểm chuẩn ngay trên từng thẻ cảnh!
• Với dự án cũ hoặc cảnh tự gõ thô, bấm "✦ Chuốt Đạo diễn" để tự động nâng cấp lên chuẩn 10 mục bằng 1 click.

BƯỚC 3 · Copy prompt 10 mục sang muse.ai / Google Flow tạo video
• Bấm "Mở muse.ai" (hoặc "Flow") đã đăng nhập sẵn trên trình duyệt của bạn.
• Trên từng card cảnh, bấm "📋 Copy Prompt" — DoRa tự lọc CHỈ giữ các nhân vật xuất hiện trong cảnh đó + giữ nguyên môi trường/giọng kể nhất quán + đầy đủ 10 mục chuẩn Đạo diễn.
• Dán prompt sang muse.ai tạo video rồi tải từng clip MP4 về chung 1 thư mục.

BƯỚC 4 · Nạp clip về DoRa → Ghép MP4 hoàn chỉnh + Phụ đề Việt
• Bấm "Nạp clip về" → chọn toàn bộ clip MP4 vừa tải → DoRa tự khớp đúng Cảnh 01..N.
• Bấm "Ghép MP4" → xuất final_merged.mp4 + subtitle_vi.srt mà KHÔNG làm hỏng file clip gốc!
"""


@dataclass
class SceneCard:
    title: str = ''
    prompt: str = ''
    narration: str = ''
    voice_direction: str = ''
    duration: int = 8
    status: str = 'Chưa chạy'
    video_path: str = ''
    error: str = ''

    def to_dict(self) -> dict:
        return {
            'title': self.title,
            'prompt': self.prompt,
            'narration': self.narration,
            'voice_direction': self.voice_direction,
            'duration': int(self.duration),
            'status': self.status,
            'video_path': self.video_path,
            'error': self.error,
        }

    @classmethod
    def from_dict(cls, raw: dict) -> 'SceneCard':
        try:
            dur = max(3, min(30, int(raw.get('duration', 8))))
        except (TypeError, ValueError):
            dur = 8
        return cls(
            title=str(raw.get('title') or '').strip(),
            prompt=str(raw.get('prompt') or '').strip(),
            narration=str(raw.get('narration') or '').strip(),
            voice_direction=str(raw.get('voice_direction') or '').strip(),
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
    duration: int = 8
    resolution: str = '720p'
    provider: str = 'pollinations'
    visual_style: str = 'cinematic'
    auto_merge: bool = True
    add_narration: bool = True
    burn_subtitles: bool = True
    native_voice_prompt: bool = True
    orig_audio_vol: float = 0.25
    source_url: str = ''
    source_title: str = ''
    scenes: list[SceneCard] = field(default_factory=list)


def default_t2v_settings() -> dict:
    return {
        'provider': 'gemini_omni',
        'aspect_ratio': '16:9',
        'duration': 8,
        'resolution': '720p',
        'visual_style': 'cinematic',
        'scene_count': 'Tự động',
        'prefix': '',
        'auto_merge': True,
        'add_narration': True,
        'burn_subtitles': True,
        'native_voice_prompt': True,
        'orig_audio_vol': 0.25,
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
    if isinstance(raw.get('duration'), int) and not isinstance(raw.get('duration'), bool) and 3 <= raw['duration'] <= 30:
        cfg['duration'] = raw['duration']
    for key in ('auto_merge', 'add_narration', 'burn_subtitles', 'native_voice_prompt'):
        if isinstance(raw.get(key), bool):
            cfg[key] = raw[key]
    if isinstance(raw.get('orig_audio_vol'), (int, float)) and not isinstance(raw.get('orig_audio_vol'), bool):
        cfg['orig_audio_vol'] = max(0.0, min(1.0, float(raw['orig_audio_vol'])))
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
_AUDIO_DIR_LINE_RE = re.compile(
    r'^\s*(?:AUDIO|SFX|CHỈ\s*ĐẠO\s*GIỌNG|VOICE\s*DIRECTION)\s*[:：]\s*(.+)$',
    re.IGNORECASE,
)
_CHAR_ENTRY_SPLIT_RE = re.compile(
    r'(?:^|\n+|\.\s+)(?:[-•*]\s*)?(?=[^\n.:;]{1,36}:\s+)',
)
_STYLE_LABEL_RE = re.compile(
    r'^(?:visual\s*style|style|phong\s*cách|setting|bối\s*cảnh|mood|lighting|cinematography|tone|'
    r'world|environment(?:\s*(?:&|and)\s*era)?|era|color\s*palette|palette|narrator\s*voice|giọng\s*kể)$',
    re.IGNORECASE,
)
_STATIC_PHOTO_RE = re.compile(
    r'\b(?:ultra-realistic\s+)?(?:cinematic\s+)?film\s+photography\b|\bstill\s+photograph(?:y)?\b|\bphoto\s+of\b',
    re.IGNORECASE,
)

DIRECTOR_PROMPT_SECTIONS: tuple[tuple[int, str], ...] = (
    (1, 'Scene Context'),
    (2, 'Visual Style'),
    (3, 'Character & Environment Consistency'),
    (4, 'Timed Visual & Audio Timeline'),
    (5, 'Subject & Environmental Motion'),
    (6, 'Camera Direction'),
    (7, 'Voice & Sound Direction'),
    (8, 'Continuity & Transition'),
    (9, 'Negative Constraints'),
    (10, 'Technical Specifications'),
)

_SECTION_HEADING_RE = re.compile(
    r'^\s*(?:\*{0,2})\s*(10|[1-9])\.\s*'
    r'(Scene\s+Context|Visual\s+Style|Character\s*(?:&|and)\s*Environment\s+Consistency|'
    r'Timed\s+Visual\s*(?:&|and)\s*Audio\s+Timeline|Subject\s*(?:&|and)\s*Environmental\s+Motion|'
    r'Camera\s+Direction|Voice\s*(?:&|and)\s*Sound\s+Direction|Continuity\s*(?:&|and)\s*Transition|'
    r'Negative\s+Constraints|Technical\s+Specifications)\s*(?:\*{0,2})\s*[:：]\s*(.*)$',
    re.IGNORECASE,
)
_CAMERA_VERB_RE = re.compile(
    r'\b(?:dolly|tracking|track|pan|panning|tilt|tilting|crane|orbit|orbiting|handheld|'
    r'push-in|pushing\s+in|pull-back|pulling\s+back|steadicam|follow|glid(?:e|es|ing)|arc(?:s|ing)?|sweep(?:s|ing)?|rack-focus)\b',
    re.IGNORECASE,
)
_TIMELINE_STAMP_RE = re.compile(r'\[?\s*\d+(?:\.\d+)?\s*s?\s*[-–—]\s*\d+(?:\.\d+)?\s*s\s*\]?', re.IGNORECASE)
_STATIC_AUDIT_RE = re.compile(
    r'\b(?:film\s+photography|still\s+photograph(?:y)?|still\s+image|slideshow|ken\s+burns|frozen\s+frame)\b',
    re.IGNORECASE,
)


def estimate_vietnamese_speech_seconds(text: str) -> float:
    """Estimate natural unhurried cinematic Vietnamese speaking duration in seconds (~2.4 words/sec + pauses)."""
    cleaned = (text or '').strip()
    if not cleaned:
        return 0.0
    words = re.findall(r'[0-9A-Za-zÀ-ỹ]+', cleaned)
    if not words:
        return 0.0
    ellipses = len(re.findall(r'\.{2,}|…', cleaned))
    stripped = re.sub(r'\.{2,}|…', ' ', cleaned)
    major_stops = len(re.findall(r'[.?!]', stripped))
    minor_pauses = len(re.findall(r'[,;:]', stripped))
    sec = len(words) / 2.4 + ellipses * 0.45 + major_stops * 0.30 + minor_pauses * 0.16
    return round(sec, 1)


def parse_director_sections(prompt_text: str) -> dict[int, str]:
    """Parse numbered 1..10 Director Prompt sections from text into {section_num: body}."""
    sections: dict[int, list[str]] = {}
    current_num: int | None = None
    for raw_line in (prompt_text or '').splitlines():
        m = _SECTION_HEADING_RE.match(raw_line)
        if m:
            current_num = int(m.group(1))
            first = (m.group(3) or '').strip()
            sections[current_num] = [first] if first else []
            continue
        if current_num is not None:
            sections[current_num].append(raw_line.rstrip())
    return {k: '\n'.join(v).strip() for k, v in sections.items() if '\n'.join(v).strip()}


def render_director_sections(section_map: dict[int, str]) -> str:
    """Render ordered 1..10 Director Prompt sections into clean formatted text."""
    lines: list[str] = []
    for num, label in DIRECTOR_PROMPT_SECTIONS:
        body = (section_map.get(num) or '').strip()
        if not body:
            continue
        if '\n' in body:
            lines.append(f'{num}. {label}:\n{body}')
        else:
            lines.append(f'{num}. {label}: {body}')
    return '\n'.join(lines).strip()


def audit_director_prompt(
    prompt: str,
    *,
    narration: str = '',
    duration: int = 8,
    include_voice: bool = True,
) -> dict:
    """Verify a scene prompt against the 11-point Section 9 Cinema Video-AI Quality Checklist."""
    text = (prompt or '').strip()
    dur = max(3, min(30, int(duration or 8)))
    est_sec = estimate_vietnamese_speech_seconds(narration)
    sections = parse_director_sections(text)
    sections_found = len(sections)
    issues: list[str] = []
    score = 100

    if not text:
        return {
            'score': 0, 'passed': False, 'sections_found': 0,
            'est_speech_sec': est_sec, 'shot_mode': 'unspecified',
            'issues': ['Chưa có nội dung prompt.'],
        }

    # 1. Check 10-section structure
    missing_nums = [num for num, _ in DIRECTOR_PROMPT_SECTIONS if num not in sections]
    if missing_nums:
        penalty = min(40, len(missing_nums) * 5)
        score -= penalty
        if len(missing_nums) >= 4:
            issues.append(f'Chưa đủ cấu trúc 10 mục chuẩn Đạo diễn ({sections_found}/10 mục).')
        else:
            lbls = ', '.join(dict(DIRECTOR_PROMPT_SECTIONS)[n] for n in missing_nums)
            issues.append(f'Thiếu mục chuẩn: {lbls}.')

    # 2. Check static-image / slideshow risk outside section 9 (Negative Constraints)
    positive_text = '\n'.join(body for num, body in sections.items() if num != 9) if sections else text
    if _STATIC_AUDIT_RE.search(positive_text):
        score -= 22
        issues.append('Chứa từ khóa dễ gây ảnh tĩnh / slideshow (film photography / still image).')

    # 3. Timed visual/audio progression
    if not _TIMELINE_STAMP_RE.search(positive_text):
        score -= 12
        issues.append('Thiếu mốc thời gian diễn tiến [0.0s-3.0s] theo nhịp giây.')

    # 4. Explicit camera direction
    cam_scope = sections.get(6) or positive_text
    if not _CAMERA_VERB_RE.search(cam_scope):
        score -= 10
        issues.append('Chưa chỉ rõ kỹ thuật chuyển động máy quay (tracking/dolly/pan/tilt/handheld...).')

    # 5. Single continuous shot vs Multi-shot sequence consistency (no contradiction!)
    pos_low = positive_text.lower()
    has_single = bool(re.search(r'\bsingle\s+continuous\s+shot\b', pos_low))
    has_multi = bool(re.search(r'\bmulti-?shot\s+sequence\b', pos_low))
    if has_single and has_multi:
        shot_mode = 'conflict'
        score -= 15
        issues.append('Mâu thuẫn chế độ quay: vừa ghi Single continuous shot vừa ghi Multi-shot sequence.')
    elif has_single:
        shot_mode = 'single_continuous'
    elif has_multi:
        shot_mode = 'multi_shot'
    else:
        shot_mode = 'unspecified'
        score -= 6
        issues.append('Chưa ghi rõ chế độ quay (Single continuous shot hoặc Multi-shot sequence).')

    # 6. Dialogue sync & realistic reading duration
    narr_clean = (narration or '').strip()
    if include_voice and narr_clean:
        probe = narr_clean[:24].lower()
        if probe not in positive_text.lower():
            score -= 10
            issues.append('Lời thoại tiếng Việt chưa đồng bộ vào trong prompt (sẽ tự chèn khi Copy).')
        if est_sec > dur + 1.2:
            score -= 10
            issues.append(f'Lời thoại ước tính ~{est_sec:.1f}s dài hơn thời lượng cảnh {dur}s — nên tăng thời lượng hoặc rút gọn.')

    score = max(0, min(100, score))
    passed = score >= 80 and sections_found >= 9 and shot_mode != 'conflict' and not _STATIC_AUDIT_RE.search(positive_text)
    return {
        'score': score,
        'passed': passed,
        'sections_found': sections_found,
        'est_speech_sec': est_sec,
        'shot_mode': shot_mode,
        'issues': issues,
    }


def _select_scene_characters(characters: str, scene_text: str) -> str:
    """Keep only characters actually appearing in this scene (plus global Environment/Narrator/Style) when >=2 named characters exist."""
    raw = (characters or '').strip()
    if not raw:
        return ''
    chunks = [c.strip().lstrip('-•*').strip() for c in _CHAR_ENTRY_SPLIT_RE.split(raw) if c and c.strip()]
    named: list[tuple[str, str]] = []
    styles: list[str] = []
    other: list[str] = []
    for chunk in chunks:
        m = re.match(r'^([^\n.:;]{1,36}):\s+(.+)$', chunk, re.DOTALL)
        if not m:
            other.append(chunk)
            continue
        label = m.group(1).strip()
        desc = m.group(2).strip()
        if not desc:
            continue
        if _STYLE_LABEL_RE.match(label):
            styles.append(f'{label}: {desc}')
        else:
            named.append((label, f'{label}: {desc}'))

    # Only filter when there is a multi-character cast (>=2 named entries); single-character or unstructured text stays intact.
    if len(named) < 2:
        return raw

    haystack = scene_text or ''
    matched: list[str] = []
    for name, entry in named:
        pat = rf'(?<!\w){re.escape(name)}(?!\w)'
        if re.search(pat, haystack, re.IGNORECASE):
            matched.append(entry)

    out_parts = [*matched, *styles, *other]
    return '\n'.join(out_parts).strip()


def _soften_static_photo_terms(text: str) -> str:
    """Replace still-photography phrasing that biases video AI models into generating static frames."""
    return _STATIC_PHOTO_RE.sub('live-action 35mm cinema motion footage', text)


def parse_prompt_txt(text: str, *, default_duration: int = 8) -> tuple[str, list[SceneCard]]:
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
    current_audio: list[str] = []
    found_header = False

    def flush():
        nonlocal current_title, current_prompt, current_narration, current_audio
        p_text = '\n'.join(current_prompt).strip()
        n_text = ' '.join(current_narration).strip()
        a_text = ' '.join(current_audio).strip()
        if p_text or current_title:
            idx = len(scenes) + 1
            title = current_title or f'SCENE {idx}'
            scenes.append(SceneCard(
                title=title,
                prompt=p_text or title,
                narration=n_text,
                voice_direction=a_text,
                duration=default_duration,
            ))
        current_title = ''
        current_prompt = []
        current_narration = []
        current_audio = []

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
                continue
            am = _AUDIO_DIR_LINE_RE.match(line)
            if am:
                current_audio.append(am.group(1).strip())
                continue
            if line.strip() or current_prompt:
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
        a_lines = []
        for ln in blk.splitlines():
            vm = _VOICE_LINE_RE.match(ln)
            if vm:
                n_lines.append(vm.group(1).strip())
                continue
            am = _AUDIO_DIR_LINE_RE.match(ln)
            if am:
                a_lines.append(am.group(1).strip())
                continue
            p_lines.append(ln.strip())
        prompt_text = ' '.join(p_lines).strip()
        if prompt_text:
            scenes.append(SceneCard(
                title=f'SCENE {idx}',
                prompt=prompt_text,
                narration=' '.join(n_lines).strip(),
                voice_direction=' '.join(a_lines).strip(),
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
        if getattr(card, 'voice_direction', '').strip():
            parts.append(f'AUDIO: {card.voice_direction.strip()}')
        parts.append('')
    return '\n'.join(parts).strip() + '\n'


def compose_scene_prompt(
    card: SceneCard,
    *,
    characters: str = '',
    prefix: str = '',
    filter_characters: bool = False,
) -> str:
    bits: list[str] = []
    if prefix and prefix.strip():
        bits.append(prefix.strip())
    char_block = (characters or '').strip()
    if char_block and filter_characters:
        char_block = _select_scene_characters(char_block, f'{card.title}\n{card.prompt}\n{card.narration}')
    if char_block:
        bits.append(f'Consistent characters & style:\n{char_block}' if '\n' in char_block else f'Consistent characters & style: {char_block}')
    if card.prompt and card.prompt.strip():
        bits.append(card.prompt.strip())
    elif card.title and card.title.strip():
        bits.append(card.title.strip())
    return '\n'.join(bits).strip()


def _strip_embedded_voice_section(prompt_text: str) -> str:
    """Remove an embedded AUDIO & VIETNAMESE VOICE block when user explicitly wants a silent visual-only prompt."""
    cleaned = re.sub(
        r'\n*\s*AUDIO\s*&\s*VIETNAMESE\s*VOICE\s*[:：].*$',
        '',
        prompt_text or '',
        flags=re.IGNORECASE | re.DOTALL,
    )
    return cleaned.strip()


def _default_negative_constraints(*, include_voice: bool) -> str:
    base = (
        'No static images, no slideshow effect, no Ken Burns fake zoom/pan on still frames, '
        'no frozen frames, no jittery or rubbery motion, no anatomical distortion or extra limbs, '
        'no flickering lighting, no character face/clothing/prop drift, no illogical sudden jump cuts, '
        'no on-screen text, captions, subtitles, or watermarks.'
    )
    if include_voice:
        return base[:-1] + ', no unintended lip movement on silent characters during off-screen narration, no rushed or truncated Vietnamese speech.'
    return base[:-1] + ', no spoken dialogue or moving lips.'


def format_scene_prompt_for_web(
    card: SceneCard,
    *,
    characters: str = '',
    prefix: str = '',
    aspect_ratio: str = '',
    duration: int | None = None,
    include_voice: bool = False,
) -> str:
    """Format a 10-section Cinema Director prompt ready to paste into muse.ai, Google Flow, or PixVerse.

    Always follows the 10 mandatory sections:
      1. Scene Context · 2. Visual Style · 3. Character & Environment Consistency
      4. Timed Visual & Audio Timeline · 5. Subject & Environmental Motion · 6. Camera Direction
      7. Voice & Sound Direction · 8. Continuity & Transition · 9. Negative Constraints · 10. Technical Specifications

    - Filters multi-character cast blocks so ONLY characters appearing in this scene (plus global Environment/Style/Narrator) are included.
    - Sanitizes static photography wording outside Negative Constraints.
    - When include_voice=True: preserves verbatim Vietnamese dialogue/narration with explicit lip-sync vs off-screen VO direction and synced Foley SFX.
    - When include_voice=False: enforces silent ambient-SFX-only mode and NEVER leaks VOICE/narration lines.
    """
    raw_prompt = (card.prompt or '').strip()
    if not raw_prompt and not (card.title or '').strip():
        return ''

    dur = duration if (isinstance(duration, int) and 3 <= duration <= 30) else int(getattr(card, 'duration', 8) or 8)
    ratio = aspect_ratio if aspect_ratio in T2V_ASPECT_RATIOS else '16:9'
    pref_clean = _soften_static_photo_terms((prefix or '').strip())
    char_filtered = _soften_static_photo_terms(
        _select_scene_characters(characters or '', f'{card.title}\n{raw_prompt}\n{card.narration}')
    )
    narr = (card.narration or '').strip()
    vdir = (getattr(card, 'voice_direction', '') or '').strip()
    shot_mode = 'Single continuous shot' if dur <= 12 else 'Multi-shot sequence (purposeful motivated cuts only)'

    parsed = parse_director_sections(raw_prompt)
    if len(parsed) >= 7:
        # Already structured in 10-section format: clean, synchronize edits, and ensure all 10 sections exist.
        sec: dict[int, str] = {}
        for num, body in parsed.items():
            sec[num] = body if num == 9 else _soften_static_photo_terms(body)

        if 1 not in sec:
            sec[1] = f'Cinematic storytelling scene advancing the script ({(card.title or "Scene").strip()}).'
        if pref_clean:
            cur_style = sec.get(2, '')
            if pref_clean.lower() not in cur_style.lower():
                sec[2] = f'{pref_clean}; {cur_style}' if cur_style else pref_clean
        elif 2 not in sec:
            sec[2] = T2V_VISUAL_STYLES['cinematic'][1]

        if char_filtered:
            cur_cons = sec.get(3, '')
            if not cur_cons:
                sec[3] = char_filtered
            else:
                cur_cons_low = cur_cons.lower()
                cur_voice_low = sec.get(7, '').lower()
                missing_lines: list[str] = []
                for raw_ln in char_filtered.splitlines():
                    ln = raw_ln.strip()
                    if not ln:
                        continue
                    # Avoid duplicating Visual Style (already in Section 2) or Narrator Voice (already in Section 7)
                    if sec.get(2) and re.match(r'^(?:visual\s+style|art\s+style|style|color\s+palette)\s*:', ln, re.IGNORECASE):
                        continue
                    if cur_voice_low and re.match(r'^(?:narrator(?:\s+voice)?|voice\s+cast)\s*:', ln, re.IGNORECASE) and 'narrator' in cur_voice_low:
                        continue
                    if ln[:22].lower() in cur_cons_low:
                        continue
                    m_ent = re.match(r'^([^:]{1,36}):\s+(.+)$', ln)
                    if m_ent:
                        ent_name = m_ent.group(1).strip().lower()
                        ent_words = [w for w in re.findall(r'[0-9A-Za-zÀ-ỹ]{4,}', m_ent.group(2).lower())][:6]
                        overlap = sum(1 for w in ent_words if w in cur_cons_low)
                        if ent_name in cur_cons_low and ent_words and overlap >= max(2, len(ent_words) // 2):
                            continue
                    missing_lines.append(ln)
                if missing_lines:
                    sec[3] = f'{cur_cons}\n' + '\n'.join(missing_lines)
        elif 3 not in sec:
            sec[3] = 'Maintain strict consistency of character appearance, wardrobe, era, architecture, lighting, and spatial layout.'

        if not include_voice:
            # Scrub any verbatim Vietnamese narration from Section 4 & enforce ambient-only Sections 7, 9, 10
            if 4 in sec and narr:
                sec[4] = re.sub(rf'["“]{re.escape(narr)}["”]', '(ambient visual beat)', sec[4], flags=re.IGNORECASE)
            sec[7] = (
                'Ambient atmosphere and realistic Foley SFX synced to on-screen physical actions only; '
                'strictly NO spoken dialogue or voice-over; on-screen characters keep mouths closed with no lip movement.'
            )
            if 9 in sec and 'no spoken dialogue' not in sec[9].lower():
                sec[9] = sec[9].rstrip('. ') + ', no spoken dialogue or moving lips.'
        else:
            cur_voice = sec.get(7, '')
            probe = narr[:24].lower() if narr else ''
            combined_low = (sec.get(4, '') + '\n' + cur_voice).lower()
            if narr and probe not in combined_low:
                voice_add = (
                    f'Spoken Vietnamese line (preserve verbatim with natural Vietnamese pronunciation, emotional pacing, and clear emphasis; '
                    f'synchronize lip movement ONLY if a character speaks on screen, otherwise deliver as off-screen narrator voice-over with characters keeping mouths closed): "{narr}"'
                )
                if vdir and len(cur_voice) < 60:
                    voice_add += f' Vocal & SFX cue: {vdir}.'
                sec[7] = f'{cur_voice}\n{voice_add}'.strip() if cur_voice else voice_add
            elif vdir and len(cur_voice) < 60 and vdir[:22].lower() not in combined_low:
                sec[7] = f'{cur_voice}\nVocal & SFX cue: {vdir}'.strip() if cur_voice else vdir
            elif 7 not in sec:
                sec[7] = 'Natural Vietnamese voice delivery synced to on-screen emotional pacing, layered with timed Foley SFX and subtle supporting atmosphere.'

        if 5 not in sec:
            sec[5] = 'Continuous real-time subject action with natural breathing, micro-expressions, physical cause-and-effect interaction, and living environmental motion (wind, light, atmosphere).'
        if 6 not in sec:
            sec[6] = f'{shot_mode}; purposeful smooth tracking/dolly movement revealing natural depth parallax and character emotion.'
        if 8 not in sec:
            sec[8] = 'Maintain exact spatial direction, lighting continuity, and natural motion handoff into the following scene.'
        if 9 not in sec:
            sec[9] = _default_negative_constraints(include_voice=include_voice)

        cam_low = sec.get(6, '').lower()
        effective_shot = (
            'Multi-shot sequence' if re.search(r'\bmulti-?shot\s+sequence\b', cam_low)
            else ('Single continuous shot' if re.search(r'\bsingle\s+continuous\s+shot\b', cam_low) else shot_mode)
        )
        cur_tech = sec.get(10, '')
        cur_tech_has_voice_conflict = (not include_voice) and bool(
            re.search(r'\b(vietnamese\s+(?:voice|audio)|voice-?over|dialogue)\b', cur_tech, re.IGNORECASE)
            and 'no spoken dialogue' not in cur_tech.lower()
        )
        tech_bits = [
            f'Duration: {dur}s',
            f'Aspect ratio: {ratio}',
            effective_shot,
            '24fps cinematic live-action motion',
            'Native synchronized Vietnamese audio & Foley SFX' if include_voice else 'Ambient Foley SFX only (no spoken dialogue)',
        ]
        if cur_tech and f'{dur}s' in cur_tech and ratio in cur_tech and not cur_tech_has_voice_conflict:
            sec[10] = cur_tech
        else:
            sec[10] = '; '.join(tech_bits) + '.'
        return render_director_sections(sec)

    # Legacy / rough prompt -> auto-structure cleanly into the exact 10-Section Cinema Director Standard!
    prompt_body = raw_prompt
    if not include_voice:
        prompt_body = _strip_embedded_voice_section(prompt_body)
    prompt_body = _soften_static_photo_terms(prompt_body)
    if not prompt_body:
        prompt_body = (card.title or '').strip()

    style_line = pref_clean or T2V_VISUAL_STYLES['cinematic'][1]
    cons_line = char_filtered or 'Maintain strict consistency of character appearance, wardrobe, props, architecture, lighting, and local atmosphere throughout the shot.'

    if include_voice:
        if narr:
            voice_sec = (
                f'Native Vietnamese speech (preserve verbatim; natural pronunciation, emotional cadence, clear pauses and word emphasis; '
                f'use natural lip-sync ONLY if a character speaks on screen, otherwise deliver as off-screen narrator voice-over with characters keeping mouths closed): "{narr}"'
            )
            if vdir:
                voice_sec += f'\nVocal delivery & SFX cue: {vdir}'
            else:
                voice_sec += '\nSoundscape: Realistic Foley SFX timed to every physical movement, authentic environmental ambience, subtle emotional underscore that never overpowers voice.'
        elif vdir:
            voice_sec = f'Vocal delivery & soundscape: {vdir}'
        else:
            voice_sec = 'Natural expressive Vietnamese voice delivery matched to the scene mood, layered with timed Foley SFX and authentic environmental ambience.'
    else:
        voice_sec = (
            'Ambient atmosphere and realistic Foley SFX synced to on-screen motion only; '
            'strictly NO spoken dialogue or voice-over; on-screen characters keep mouths closed.'
        )

    sec_map = {
        1: f'Live-action narrative beat depicting {(card.title or "this scene").strip()} with clear story progression and emotional weight.',
        2: style_line,
        3: cons_line,
        4: prompt_body,
        5: 'Continuous real-time subject motion (clear start state, active physical progression, micro-expressions, breathing, realistic weight/inertia) combined with living environmental motion (wind, fabric/hair movement, atmospheric light and physical cause-and-effect reactions).',
        6: f'{shot_mode}; purposeful smooth camera movement (tracking/dolly/handheld follow as motivated by action) creating natural perspective change and depth parallax.',
        7: voice_sec,
        8: 'Preserve consistent character positioning, movement vector, lighting direction, and environmental state for a seamless transition into the next scene.',
        9: _default_negative_constraints(include_voice=include_voice),
        10: (
            f'Duration: {dur}s; Aspect ratio: {ratio}; {shot_mode}; 24fps fluid live-action cinematic video; '
            + ('synchronized native Vietnamese voice & ambient Foley SFX.'
               if include_voice else
               'ambient Foley SFX only (no spoken dialogue).')
        ),
    }
    return render_director_sections(sec_map)


def export_clean_prompts_txt(
    characters: str,
    scenes: list[SceneCard],
    *,
    prefix: str = '',
    aspect_ratio: str = '',
    include_voice: bool = False,
) -> str:
    """Export Muse/Flow-ready prompts to .txt (supports both Director Native Voice mode and clean visual-only mode)."""
    parts: list[str] = []
    char_clean = _soften_static_photo_terms((characters or '').strip())
    if char_clean and not include_voice:
        parts.extend([
            '[CHARACTERS Description]',
            char_clean,
            '[END CHARACTERS Description]',
            '',
        ])
    pref = (prefix or '').strip()
    for idx, card in enumerate(scenes, 1):
        title = card.title.strip()
        if not _SCENE_HEADER_RE.match(title):
            title = f'SCENE {idx}: {title}' if title else f'SCENE {idx}'
        parts.append(title)
        if include_voice:
            parts.append(format_scene_prompt_for_web(
                card,
                characters=char_clean,
                prefix=pref,
                aspect_ratio=aspect_ratio,
                duration=int(card.duration or 8),
                include_voice=True,
            ))
        else:
            prompt_line = _soften_static_photo_terms(_strip_embedded_voice_section(card.prompt.strip()))
            if pref and prompt_line:
                parts.append(f'{_soften_static_photo_terms(pref)} {prompt_line}')
            elif prompt_line:
                parts.append(prompt_line)
        parts.append('')
    return '\n'.join(parts).strip() + '\n'


_EXPLICIT_SCENE_NUM_RE = re.compile(
    r'(?:^|[\s_\-])(?:scene|canh|cảnh|clip|shot|part|s)[\s_\-#]*(\d{1,3})(?!\d)|^(\d{1,3})(?:[\s_\-.]|$)',
    re.IGNORECASE,
)
_DUP_BASE_RE = re.compile(r'^(.*?)(?:\s*\((\d{1,3})\))?$')


def _natural_sort_key(text: str) -> list[tuple[int, int | str]]:
    return [
        (1, int(tok)) if tok.isdigit() else (0, tok.lower())
        for tok in re.split(r'(\d+)', text)
        if tok
    ]


def _extract_explicit_scene_num(stem: str) -> int | None:
    m = _EXPLICIT_SCENE_NUM_RE.search(stem.strip())
    if not m:
        return None
    raw = m.group(1) or m.group(2)
    if not raw:
        return None
    num = int(raw)
    return num if 1 <= num <= 999 else None


def _is_usable_video_file(path: Path) -> bool:
    if not path.is_file():
        return False
    name = path.name.lower()
    if name.startswith('.'):
        return False
    if path.suffix.lower() not in VIDEO_FILE_EXTS:
        return False
    if name.startswith('final_merged') or name.endswith(('.merging.mp4', '.narr.mp4')):
        return False
    try:
        return path.stat().st_size > 0
    except OSError:
        return False


def match_clips_to_scenes(
    paths_or_dir: Path | list[Path] | tuple[Path, ...],
    scene_count: int = 0,
) -> tuple[dict[int, Path], list[Path], list[Path]]:
    """Smartly sort and assign downloaded video clips (from muse.ai/Flow/PixVerse) to 0-based scene indices.

    Returns (assignments_by_idx, extra_clips, ordered_clips).
    - Uses explicit scene numbering (scene_1, canh_2, 03_intro, 2.mp4) when present and unambiguous.
    - Uses natural numeric ordering for browser duplicate series (video.mp4, video (1).mp4, video (2).mp4).
    - Falls back to chronological download order (mtime ascending) for random/UUID web download names.
    """
    if isinstance(paths_or_dir, (str, Path)):
        base = Path(paths_or_dir)
        candidates = [p for p in base.iterdir() if _is_usable_video_file(p)] if base.is_dir() else (
            [base] if _is_usable_video_file(base) else []
        )
    else:
        candidates = [Path(p) for p in paths_or_dir if _is_usable_video_file(Path(p))]

    if not candidates:
        return {}, [], []

    explicit_map: dict[Path, int] = {}
    for p in candidates:
        num = _extract_explicit_scene_num(p.stem)
        if num is not None:
            explicit_map[p] = num

    # Case 1: All files have unique explicit scene numbers -> honor exact scene numbers when matching existing board.
    all_explicit_unique = (
        len(explicit_map) == len(candidates)
        and len(set(explicit_map.values())) == len(candidates)
    )
    if all_explicit_unique:
        ordered = sorted(candidates, key=lambda p: (explicit_map[p], _natural_sort_key(p.stem)))
        if scene_count > 0:
            assignments: dict[int, Path] = {}
            extra: list[Path] = []
            for p in ordered:
                idx = explicit_map[p] - 1
                if 0 <= idx < scene_count:
                    assignments[idx] = p
                else:
                    extra.append(p)
            return assignments, extra, ordered
        return {i: p for i, p in enumerate(ordered)}, [], ordered

    # Case 2: Shared base name with browser duplicate numbers like clip.mp4, clip (1).mp4, clip (2).mp4
    dup_bases = set()
    has_dup_index = False
    for p in candidates:
        m = _DUP_BASE_RE.match(p.stem.strip())
        if m:
            dup_bases.add(m.group(1).strip().lower())
            if m.group(2):
                has_dup_index = True
    if has_dup_index and len(dup_bases) == 1:
        def _dup_key(p: Path) -> tuple[int, list]:
            m = _DUP_BASE_RE.match(p.stem.strip())
            n = int(m.group(2)) if (m and m.group(2)) else 0
            return (n, _natural_sort_key(p.stem))
        ordered = sorted(candidates, key=_dup_key)
    else:
        # Case 3: Random web filenames (e.g. muse_f9a1c.mp4) -> chronological download order (oldest = Scene 1)
        def _mtime_key(p: Path) -> tuple[int, list]:
            try:
                mt = p.stat().st_mtime_ns
            except OSError:
                mt = 0
            return (mt, _natural_sort_key(p.stem))
        ordered = sorted(candidates, key=_mtime_key)

    if scene_count > 0:
        assignments = {i: p for i, p in enumerate(ordered[:scene_count])}
        extra = ordered[scene_count:]
        return assignments, extra, ordered
    return {i: p for i, p in enumerate(ordered)}, [], ordered


def save_t2v_project(path: Path, project: StoryboardProject) -> Path:
    data = {
        'version': 2,
        'characters': project.characters,
        'prefix': project.prefix,
        'aspect_ratio': project.aspect_ratio,
        'duration': project.duration,
        'resolution': project.resolution,
        'provider': project.provider,
        'visual_style': project.visual_style,
        'auto_merge': project.auto_merge,
        'add_narration': project.add_narration,
        'burn_subtitles': project.burn_subtitles,
        'native_voice_prompt': bool(project.native_voice_prompt),
        'orig_audio_vol': float(project.orig_audio_vol),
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
    try:
        dur = max(3, min(30, int(raw.get('duration') or 8)))
    except (TypeError, ValueError):
        dur = 8
    try:
        orig_vol = max(0.0, min(1.0, float(raw.get('orig_audio_vol', 0.25))))
    except (TypeError, ValueError):
        orig_vol = 0.25
    return StoryboardProject(
        characters=str(raw.get('characters') or ''),
        prefix=str(raw.get('prefix') or ''),
        aspect_ratio=str(raw.get('aspect_ratio') or '16:9') if raw.get('aspect_ratio') in T2V_ASPECT_RATIOS else '16:9',
        duration=dur,
        resolution=str(raw.get('resolution') or '720p') if raw.get('resolution') in T2V_RESOLUTIONS else '720p',
        provider=str(raw.get('provider') or 'gemini_omni') if raw.get('provider') in T2V_PROVIDERS else 'gemini_omni',
        visual_style=str(raw.get('visual_style') or 'cinematic') if raw.get('visual_style') in T2V_VISUAL_STYLES else 'cinematic',
        auto_merge=bool(raw.get('auto_merge', True)),
        add_narration=bool(raw.get('add_narration', True)),
        burn_subtitles=bool(raw.get('burn_subtitles', True)),
        native_voice_prompt=bool(raw.get('native_voice_prompt', True)),
        orig_audio_vol=orig_vol,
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
        if line.upper().startswith(('WEBVTT', 'KIND:', 'LANGUAGE:', 'NOTE', 'STYLE', 'REGION')):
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


def _run_subprocess_checked(
    args: list[str],
    *,
    env: dict[str, str],
    stop: Event | None,
    timeout: int = 300,
    cwd: Path | None = None,
) -> tuple[int, str]:
    no_win = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    chunks: list[bytes] = []
    with subprocess.Popen(
        [str(a) for a in args],
        stdin=subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
        cwd=str(cwd) if cwd is not None else None,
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
                friendly = format_ytdlp_error(out2 or out, has_cookies=bool(cookies_file))
                raise RuntimeError(friendly)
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


def is_youtube_url(source: str) -> bool:
    """Return True if source is a public YouTube watch/shorts/youtu.be URL."""
    cleaned = extract_source(source)
    parsed = urllib.parse.urlparse(cleaned)
    if parsed.scheme not in ('http', 'https'):
        return False
    host = (parsed.hostname or '').lower().lstrip('www.')
    return host in ('youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be')


def _fetch_youtube_oembed_title(url: str) -> str:
    """Best-effort title lookup via YouTube's public oEmbed endpoint (no auth/yt-dlp needed)."""
    try:
        endpoint = 'https://www.youtube.com/oembed?url=' + urllib.parse.quote(url, safe='') + '&format=json'
        req = urllib.request.Request(endpoint, headers={'Accept': 'application/json', 'User-Agent': 'DoRaStudio/3.0'})
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode('utf-8', errors='replace'))
        if isinstance(data, dict):
            return str(data.get('title') or '').strip()[:240]
    except Exception:
        pass
    return ''


def _timeline_beats_guide(target_duration: int) -> str:
    dur = max(4, min(30, int(target_duration or 8)))
    if dur <= 6:
        mid = round(dur / 2.0, 1)
        return f'2 nhịp liên tục: [0.0s-{mid:.1f}s] ... [{mid:.1f}s-{dur:.1f}s] ...'
    if dur <= 12:
        b1 = round(dur * 0.32, 1)
        b2 = round(dur * 0.68, 1)
        return f'3 nhịp liên tục: [0.0s-{b1:.1f}s] ... [{b1:.1f}s-{b2:.1f}s] ... [{b2:.1f}s-{dur:.1f}s] ...'
    if dur <= 20:
        step = round(dur / 4.0, 1)
        return f'4 nhịp liên tục: [0.0s-{step:.1f}s] ... [{step:.1f}s-{step * 2:.1f}s] ... [{step * 2:.1f}s-{step * 3:.1f}s] ... [{step * 3:.1f}s-{dur:.1f}s] ...'
    step = round(dur / 5.0, 1)
    return f'5 nhịp liên tục: [0.0s-{step:.1f}s] ... [{step:.1f}s-{step * 2:.1f}s] ... [{step * 2:.1f}s-{step * 3:.1f}s] ... [{step * 3:.1f}s-{step * 4:.1f}s] ... [{step * 4:.1f}s-{dur:.1f}s] ...'


def _director_core_rubric(
    visual_style: str,
    aspect_ratio: str,
    target_duration: int,
    *,
    native_voice: bool = True,
) -> str:
    """Shared 10-Section Cinema Video-AI Director Standard applied by default to ALL storyboards and enhancements."""
    style_name, style_desc = T2V_VISUAL_STYLES.get(visual_style, T2V_VISUAL_STYLES['cinematic'])
    dur = max(4, min(30, int(target_duration or 8)))
    beats_guide = _timeline_beats_guide(dur)
    min_words = max(6, round(dur * 1.8))
    max_words = max(12, round(dur * 2.5))
    shot_mode_hint = (
        'Single continuous shot (1 cú máy liên tục không cắt cảnh — ưu tiên cho clip ≤ 12s)'
        if dur <= 12 else
        'Chọn RÕ RÀNG 1 chế độ duy nhất: Single continuous shot HOẶC Multi-shot sequence (ghi rõ mốc cắt cảnh có động cơ), TUYỆT ĐỐI không mâu thuẫn hai chế độ.'
    )

    if native_voice:
        voice_standard = (
            '6. CHẤT LƯỢNG ÂM THANH & LỜI THOẠI TIẾNG VIỆT (Chế độ Muse / Flow tự tạo giọng):\n'
            '   - Giọng tiếng Việt tự nhiên, rõ ràng, đúng ngữ điệu, nhất quán chất giọng người kể & từng nhân vật xuyên suốt phim.\n'
            '   - Phân bổ tốc độ nói thực tế (~2.2–2.5 từ/giây, kèm khoảng nghỉ cảm xúc), KHÔNG cắt ngang câu thoại hay ép đọc nhanh.\n'
            f'   - Độ dài lời thoại/thuyết minh gợi ý cho cảnh {dur}s: khoảng {min_words}–{max_words} từ (nếu câu thoại gốc dài hơn, hãy tăng nhẹ "duration" cho đủ thời gian đọc tự nhiên, tối đa 30s).\n'
            '   - PHÂN BIỆT BẮT BUỘC:\n'
            '     * Nếu nhân vật trực tiếp nói trên hình: yêu cầu đồng bộ khẩu hình tự nhiên (natural Vietnamese lip-sync), rõ biểu cảm môi/hơi thở.\n'
            '     * Nếu là lời thuyết minh ngoài khung hình (off-screen narrator voice-over): BẮT BUỘC ghi rõ nhân vật trên hình KHÔNG mấp máy môi (characters keep mouths closed, no lip movement).\n'
            '   - Hiệu ứng âm thanh (Foley SFX) khớp ĐÚNG thời điểm hành động diễn ra; âm thanh môi trường đúng bối cảnh; nhạc nền hỗ trợ cảm xúc không lấn át thoại.\n'
        )
        sec7_spec = (
            '7. Voice & Sound Direction: Specify exact speaker (on-screen character with natural lip-sync OR off-screen narrator voice-over with silent characters keeping mouths closed), '
            'consistent gender/age/Vietnamese region/timbre, natural cadence, emotional pauses (...), word emphasis, verbatim Vietnamese line in double quotes "...", '
            'exact timestamped Foley SFX, ambient soundscape, and subtle non-intrusive underscore.'
        )
        sec9_voice_neg = 'no unintended lip movement on silent characters during off-screen narration, no rushed or cut-off Vietnamese speech'
    else:
        voice_standard = (
            '6. CHẤT LƯỢNG ÂM THANH (Chế độ DoRa lồng tiếng riêng — hình ảnh thuần + SFX):\n'
            '   - Trong trường "prompt", mục 7 chỉ mô tả âm thanh môi trường & Foley SFX khớp từng thời điểm hành động; TUYỆT ĐỐI không có giọng nói/thoại đè và nhân vật trên hình không mấp máy môi nói.\n'
            f'   - Vẫn viết đầy đủ trường "narration" tiếng Việt chuẩn kịch bản ({min_words}–{max_words} từ) để DoRa lồng tiếng & gắn phụ đề khớp hình ảnh.\n'
        )
        sec7_spec = (
            '7. Voice & Sound Direction: Ambient atmosphere and exact timestamped Foley SFX synced to on-screen physical actions ONLY; '
            'strictly NO spoken dialogue or voice-over; on-screen characters keep mouths closed with no lip movement.'
        )
        sec9_voice_neg = 'no spoken dialogue, no moving lips on characters'

    return (
        'VAI TRÒ CHUYÊN MÔN (hoạt động đồng thời 6 vai trò):\n'
        '• Đạo diễn điện ảnh · Biên kịch & Phân cảnh · Đạo diễn hình ảnh (DoP) · Chuyên gia Chuyển động & VFX · '
        'Chuyên gia Thiết kế Âm thanh & Đồng bộ lời thoại · Chuyên gia Prompt Engineering Video AI (Muse AI / Veo 3 / Flow / Kling).\n'
        f'Phong cách mục tiêu ({style_name}): {style_desc}\n'
        f'Tỷ lệ khung hình: {aspect_ratio} · Thời lượng mục tiêu mỗi cảnh: {dur}s · Chế độ quay gợi ý: {shot_mode_hint}\n\n'
        'THỨ TỰ ƯU TIÊN BẮT BUỘC (KHÔNG BAO GIỜ ĐÁNH ĐỔI):\n'
        'Tính chính xác của kịch bản → Đồng bộ lời thoại & hình ảnh → Chuyển động thực sự → Tính liên tục → Cảm xúc & Kể chuyện → Thẩm mỹ → Hiệu ứng kỹ thuật.\n\n'
        'TIÊU CHUẨN CỐT LÕI:\n'
        '1. ĐỒNG BỘ TUYỆT ĐỐI KỊCH BẢN – THOẠI – HÌNH ẢNH:\n'
        '   - Phân tích sâu ý nghĩa, ngữ cảnh, cảm xúc từng câu thoại/thuyết minh gốc; KHÔNG tự ý xuyên tạc, thêm bớt hay làm sai lệch kịch bản.\n'
        '   - Mọi hành động, vật thể, sự kiện nhắc trong lời kể PHẢI hiển thị rõ bằng hình ảnh đúng thời điểm câu thoại vang lên; không mâu thuẫn thoại và không nhét cảnh đẹp vô nghĩa.\n'
        '2. BẮT BUỘC 4 LỚP CHUYỂN ĐỘNG VIDEO THỰC SỰ (CẤM TUYỆT ĐỐI ẢNH TĨNH / SLIDESHOW / KEN BURNS):\n'
        '   - CẤM các từ gợi ảnh tĩnh ngoài mục Negative Constraints: "film photography", "photograph", "photo", "still image", "portrait of", "slideshow".\n'
        '   - Subject Motion: trạng thái bắt đầu → quá trình chuyển động → trạng thái kết thúc (hành động, cử chỉ, biểu cảm vi mô, ánh mắt, nhịp thở, biến đổi vật thể).\n'
        '   - Camera Motion: chỉ rõ vị trí, hướng, tốc độ, quỹ đạo (tracking/dolly/pan/tilt/crane/orbit/handheld), thay đổi phối cảnh & parallax tự nhiên, có mục đích.\n'
        '   - Environmental Motion: gió lay cây cỏ/tóc/trang phục, sương mù/mây/nước/khói bụi trôi, ánh sáng & bóng đổ biến đổi theo diễn biến.\n'
        '   - Physical Interaction: nguyên nhân–kết quả, trọng lực, quán tính, va chạm, tỷ lệ & tốc độ chân thực.\n'
        '3. CHỈ ĐẠO ĐIỆN ẢNH & CHẾ ĐỘ QUAY NHẤT QUÁN:\n'
        '   - Phân biệt rõ "Single continuous shot" vs "Multi-shot sequence"; tuyệt đối không đưa chỉ dẫn mâu thuẫn giữa hai phương thức.\n'
        '   - Xác định 1 hành động trọng tâm rõ ràng phù hợp thời lượng; ưu tiên động từ hành động trực quan thay vì tính từ sáo rỗng; không nhồi nhét quá tải trong clip ngắn.\n'
        '4. NHẤT QUÁN XUYÊN SUỐT (characters_description):\n'
        '   - Viết MỖI NHÂN VẬT 1 DÒNG RIÊNG: "Tên: tuổi, khuôn mặt, vóc dáng, tóc, trang phục, đạo cụ, giọng nói nhất quán (giới tính/tuổi/vùng miền/âm sắc)."\n'
        '   - Thêm các dòng cố định toàn tập: "Environment & Era: ..." (kiến trúc, địa hình, văn hóa/thời đại, thời tiết, ánh sáng), "Narrator Voice: ..." (nếu có lời kể) và "Visual style: ..." (bảng màu & phong cách chuyển động).\n'
        f'{voice_standard}\n'
        'CẤU TRÚC 10 MỤC BẮT BUỘC TRONG TRƯỜNG "prompt" CỦA MỖI CẢNH\n'
        '(Toàn bộ mô tả hình ảnh & chỉ đạo kỹ thuật viết bằng TIẾNG ANH điện ảnh chính xác; mọi câu thoại/thuyết minh TIẾNG VIỆT giữ nguyên văn trong ngoặc kép "..."):\n'
        '1. Scene Context: <Setting, narrative purpose, and emotional stakes advancing the script.>\n'
        '2. Visual Style: <Live-action/animated motion aesthetic, color palette, lighting tone, natural depth of field — zero still-photo terms.>\n'
        '3. Character & Environment Consistency: <ONLY characters actually appearing in THIS scene with exact wardrobe/props/position + consistent era/architecture/weather/lighting.>\n'
        f'4. Timed Visual & Audio Timeline: <{beats_guide} — each timestamped beat synchronizes concrete visual action, character reaction, exact Vietnamese dialogue/narration spoken at that second, and triggered SFX.>\n'
        '5. Subject & Environmental Motion: <Explicit start-to-end subject motion, micro-expressions, breathing, environmental physics (wind/fog/light), and cause-and-effect physical interaction.>\n'
        '6. Camera Direction: <Declare Single continuous shot OR Multi-shot sequence; exact lens/shot size, angle, DoF, trajectory, speed, perspective & parallax purpose.>\n'
        f'{sec7_spec}\n'
        '8. Continuity & Transition: <Spatial/temporal logic linking from previous scene and exact movement/visual/audio handoff into next scene.>\n'
        f'9. Negative Constraints: <No static images, no slideshow, no Ken Burns zoom/pan on still frames, no frozen frames, no jittery/warped motion, no anatomical distortion, no flicker, no character/wardrobe drift, no illogical cuts, {sec9_voice_neg}, no on-screen text/captions/watermarks.>\n'
        f'10. Technical Specifications: <Duration: {dur}s; Aspect ratio: {aspect_ratio}; explicit shot mode; 24fps fluid cinematic motion; realistic physics & synced audio.>\n\n'
        'KIỂM ĐỊNH CHẤT LƯỢNG BẮT BUỘC TRƯỚC KHI XUẤT JSON (TỰ RÀ SOÁT 11 TIÊU CHÍ):\n'
        'Trước khi trả về JSON, tự rà từng cảnh: (1) Hình ảnh khớp lời thoại từng giây? (2) Không mâu thuẫn kịch bản? '
        '(3) Có đủ 4 lớp chuyển động & diễn biến thật? (4) Camera được chỉ đạo cụ thể? (5) Không có nguy cơ thành slideshow/ảnh tĩnh? '
        '(6) Vật lý & tương tác hợp lý? (7) Nhân vật & bối cảnh nhất quán? (8) SFX khớp thời điểm hành động? '
        '(9) Thời lượng đủ đọc trọn câu thoại tự nhiên? (10) Độ phức tạp vừa sức mô hình Video AI? (11) Không thừa/lặp/mâu thuẫn Single vs Multi-shot?\n'
        'Nếu phát hiện bất kỳ lỗi nào, PHẢI tự sửa hoàn thiện ngay trước khi xuất kết quả.'
    )


def _storyboard_system_prompt(
    scene_count: str,
    visual_style: str,
    aspect_ratio: str,
    target_duration: int,
    *,
    native_voice: bool = True,
) -> str:
    dur = max(4, min(30, int(target_duration or 8)))
    if str(scene_count).strip().isdigit():
        count_rule = f'Chia thành ĐÚNG {int(scene_count)} cảnh (SCENE 1 đến SCENE {int(scene_count)}).'
    else:
        count_rule = 'Tự chọn số cảnh hợp lý từ 5 đến 10 cảnh theo diễn biến nội dung (mỗi cảnh là một phân đoạn điện ảnh trọn vẹn, liên kết chặt chẽ).'
    rubric = _director_core_rubric(visual_style, aspect_ratio, dur, native_voice=native_voice)
    return (
        f'{rubric}\n\n'
        'YÊU CẦU ĐẦU RA JSON DUY NHẤT:\n'
        f'• {count_rule}\n'
        '• Mỗi phần tử trong "scenes" gồm:\n'
        '  - "title": "SCENE N: <tiêu đề ngắn tiếng Việt>"\n'
        '  - "prompt": Chuỗi văn bản hoàn chỉnh chứa ĐỦ 10 MỤC đánh số từ "1. Scene Context:" đến "10. Technical Specifications:".\n'
        '  - "narration": Nguyên văn lời thoại hoặc lời thuyết minh tiếng Việt của cảnh đó (trùng khớp 100% với câu tiếng Việt trong prompt).\n'
        '  - "voice_direction": Tóm tắt ngắn tiếng Việt để hiển thị trên thẻ cảnh (ví dụ: "Lục thoại trực tiếp khớp khẩu hình, thì thầm gấp gáp · SFX: bước chân sỏi, lá trinh nữ khép").\n'
        f'  - "duration": Số giây nguyên (mặc định {dur}, tự tăng nếu câu thoại dài để không bao giờ bị cắt cụt, trong khoảng 4–30).\n'
        '• Chỉ xuất DUY NHẤT JSON hợp lệ (không thêm lời giải thích ngoài JSON):\n'
        '{"video_title": "...", "characters_description": "Name1: ...\\nEnvironment & Era: ...\\nNarrator Voice: ...\\nVisual style: ...", '
        '"scenes": [{"title": "SCENE 1: ...", "prompt": "1. Scene Context: ...\\n2. Visual Style: ...\\n...\\n10. Technical Specifications: ...", '
        '"narration": "...", "voice_direction": "...", "duration": 8}]}'
    )


def _coerce_prompt_field(item: dict) -> str:
    """Accept either formatted string 'prompt' or structured dict 'prompt'/'prompt_sections'."""
    raw_p = item.get('prompt')
    if isinstance(raw_p, str) and raw_p.strip():
        return raw_p.strip()
    sec_src = raw_p if isinstance(raw_p, dict) else item.get('prompt_sections')
    if isinstance(sec_src, dict):
        sec_map: dict[int, str] = {}
        for num, label in DIRECTOR_PROMPT_SECTIONS:
            val = (
                sec_src.get(str(num))
                or sec_src.get(label)
                or sec_src.get(label.lower())
                or sec_src.get(f'{num}. {label}')
                or ''
            )
            if isinstance(val, list):
                val = '\n'.join(str(x).strip() for x in val if str(x).strip())
            if str(val).strip():
                sec_map[num] = str(val).strip()
        if sec_map:
            return render_director_sections(sec_map)
    return ''


def _parse_storyboard_json(
    raw: str,
    *,
    target_duration: int,
    used: str,
    native_voice: bool = True,
    log: Callable[[str], None] | None = None,
) -> tuple[str, str, list[SceneCard]]:
    text = _extract_json_text(raw)
    data = _loads_lenient_json(text)
    if not isinstance(data, dict):
        s_i, e_i = text.find('{'), text.rfind('}')
        if 0 <= s_i < e_i:
            data = _loads_lenient_json(text[s_i:e_i + 1])
    if not isinstance(data, dict) or not isinstance(data.get('scenes'), list):
        raise RuntimeError('AI không trả về danh sách cảnh storyboard hợp lệ. Hãy thử bấm lại.')

    video_title = str(data.get('video_title') or data.get('title') or '').strip()[:240]
    characters = str(data.get('characters_description') or data.get('characters') or '').strip()
    scenes: list[SceneCard] = []
    passed_cnt = 0
    total_score = 0
    for idx, item in enumerate(data['scenes'], 1):
        if not isinstance(item, dict):
            continue
        prompt = _coerce_prompt_field(item)
        if not prompt:
            continue
        raw_title = str(item.get('title') or '').strip()
        if not _SCENE_HEADER_RE.match(raw_title):
            raw_title = f'SCENE {idx}: {raw_title}' if raw_title else f'SCENE {idx}'
        try:
            dur = max(3, min(30, int(item.get('duration', target_duration))))
        except (TypeError, ValueError):
            dur = int(target_duration)
        narr = str(item.get('narration') or '').strip()
        # Protect Vietnamese speech pacing: auto-extend duration if narration needs more natural speaking time.
        if native_voice and narr:
            est_sec = estimate_vietnamese_speech_seconds(narr)
            if est_sec > dur + 1.2:
                dur = min(30, max(dur, int(round(est_sec + 0.8))))
        card = SceneCard(
            title=raw_title,
            prompt=prompt,
            narration=narr,
            voice_direction=str(item.get('voice_direction') or item.get('audio_direction') or '').strip(),
            duration=dur,
        )
        audit = audit_director_prompt(card.prompt, narration=card.narration, duration=card.duration, include_voice=native_voice)
        total_score += audit['score']
        if audit['passed']:
            passed_cnt += 1
        scenes.append(card)
    if not scenes:
        raise RuntimeError('AI không tạo được cảnh nào từ kịch bản này.')
    if log:
        avg_score = round(total_score / len(scenes))
        log(
            f'AI Đạo diễn ({used}) đã biên đạo {len(scenes)} cảnh chuẩn 10 mục · '
            f'Kiểm định chất lượng: {passed_cnt}/{len(scenes)} đạt chuẩn (TB {avg_score}/100)!'
        )
    return video_title, characters, scenes


def generate_storyboard_from_youtube_gemini(
    youtube_url: str,
    *,
    scene_count: str = 'Tự động',
    visual_style: str = 'cinematic',
    aspect_ratio: str = '16:9',
    target_duration: int = 8,
    native_voice: bool = True,
    llm_model: str = '',
    llm_api_key: str = '',
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
) -> tuple[str, str, list[SceneCard]]:
    """Use Gemini's official YouTube fileUri Video Understanding API to build a 10-section storyboard directly without yt-dlp."""
    cleaned = extract_source(youtube_url)
    if not is_youtube_url(cleaned):
        raise ValueError('URL không phải link YouTube công khai hợp lệ.')
    oembed_title = _fetch_youtube_oembed_title(cleaned)
    sys_p = _storyboard_system_prompt(
        scene_count, visual_style, aspect_ratio, int(target_duration), native_voice=native_voice,
    )
    usr_p = (
        'Hãy xem và nghe thật kỹ toàn bộ nội dung video YouTube đính kèm, giữ chính xác 100% mạch truyện, thoại/thuyết minh gốc, '
        'tâm lý nhân vật và bối cảnh, sau đó biên đạo thành bộ prompt tạo video AI chuẩn Đạo diễn 10 mục '
        f'(tỷ lệ {aspect_ratio}, mỗi cảnh khoảng {int(target_duration)} giây) đã tự kiểm định 11 tiêu chí theo đúng JSON yêu cầu.'
    )
    if oembed_title:
        usr_p = f'Tiêu đề video: "{oembed_title}".\n' + usr_p
    ev = stop or Event()
    if log:
        log('Gemini Direct · Đang phân tích trực tiếp hình ảnh & lời thoại từ link YouTube theo chuẩn Đạo diễn 10 mục…')
    raw, used = _call_gemini(
        sys_p, usr_p, llm_model, llm_api_key, ev, log,
        timeout=150, file_uris=[cleaned], thinking_level='low',
    )
    ai_title, characters, scenes = _parse_storyboard_json(
        raw, target_duration=int(target_duration), used=used, native_voice=native_voice, log=log,
    )
    return oembed_title or ai_title or 'Video YouTube', characters, scenes


def generate_storyboard_from_script(
    script_text: str,
    *,
    title: str = '',
    scene_count: str = 'Tự động',
    visual_style: str = 'cinematic',
    aspect_ratio: str = '16:9',
    target_duration: int = 8,
    native_voice: bool = True,
    llm_provider: str = 'gemini',
    llm_model: str = '',
    llm_base_url: str = '',
    llm_api_key: str = '',
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
) -> tuple[str, list[SceneCard]]:
    """Turn a raw video transcript into a 10-section Cinema Director storyboard using the configured LLM."""
    cleaned_script = (script_text or '').strip()
    if not cleaned_script:
        raise ValueError('Kịch bản đầu vào đang trống.')
    prov = (llm_provider or 'gemini').strip().lower()
    if prov == 'marian':
        raise RuntimeError(
            'Chức năng phân tích kịch bản chia cảnh cần bộ dịch AI (Gemini, Groq / OpenAI, hoặc Ollama Local) '
            'ở mục "AI & Xuất Video → Bộ dịch AI". Hãy chọn Gemini / Groq và nhập API key miễn phí.'
        )
    sys_p = _storyboard_system_prompt(
        scene_count, visual_style, aspect_ratio, int(target_duration), native_voice=native_voice,
    )
    usr_payload = {
        'video_title': (title or '')[:240],
        'aspect_ratio': aspect_ratio,
        'target_duration_sec': int(target_duration),
        'native_vietnamese_voice_in_video': bool(native_voice),
        'script': cleaned_script[:14000],
    }
    usr_p = (
        'Dựa vào kịch bản gốc sau, hãy biên đạo thành bộ prompt tạo video AI chuẩn Đạo diễn 10 mục '
        '(đồng bộ tuyệt đối thoại-hình ảnh, đủ 4 lớp chuyển động thật, đã tự kiểm định 11 tiêu chí) và trả về JSON:\n'
        + json.dumps(usr_payload, ensure_ascii=False)
    )
    ev = stop or Event()
    if log:
        log(f'AI Đạo diễn ({prov}) · Đang phân tích kịch bản & biên đạo chuẩn 10 mục cho từng cảnh…')
    if prov == 'gemini':
        raw, used = _call_gemini(sys_p, usr_p, llm_model, llm_api_key, ev, log, timeout=120, thinking_level='low')
    elif prov == 'openai':
        raw, used = _call_openai_compat(sys_p, usr_p, llm_model, llm_base_url, llm_api_key, ev, log, timeout=120)
    elif prov == 'ollama':
        raw, used = _call_ollama(sys_p, usr_p, llm_model, llm_base_url, ev, log, timeout=150)
    else:
        raise RuntimeError(f'Bộ AI không được hỗ trợ để tạo storyboard: {prov}')

    _ai_title, characters, scenes = _parse_storyboard_json(
        raw, target_duration=int(target_duration), used=used, native_voice=native_voice, log=log,
    )
    return characters, scenes


def build_storyboard_from_source(
    source: str,
    *,
    cookies_file: Path | None = None,
    whisper_model: str = 'small',
    scene_count: str = 'Tự động',
    visual_style: str = 'cinematic',
    aspect_ratio: str = '16:9',
    target_duration: int = 8,
    native_voice: bool = True,
    llm_provider: str = 'gemini',
    llm_model: str = '',
    llm_base_url: str = '',
    llm_api_key: str = '',
    gemini_fallback_model: str = '',
    gemini_fallback_api_key: str = '',
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
    progress: Callable[[float, str], None] | None = None,
) -> tuple[str, str, list[SceneCard]]:
    """Read script/video from YouTube or local file and divide into 10-section Cinema Director storyboard scenes.

    For public YouTube links: tries fast caption/audio extraction first; if YouTube blocks local
    yt-dlp downloads (e.g. 'Sign in to confirm you're not a bot'), automatically falls back to
    Gemini's official YouTube fileUri Video Understanding API when a Gemini API key is available.
    """
    cleaned = extract_source(source)
    if not cleaned:
        raise ValueError('Hãy dán link YouTube / video hoặc chọn tệp video trên máy.')

    yt_link = is_youtube_url(cleaned)
    gem_key = (llm_api_key if llm_provider == 'gemini' else gemini_fallback_api_key).strip()
    gem_model = (llm_model if llm_provider == 'gemini' else gemini_fallback_model).strip()

    try:
        title, transcript = extract_script_from_source(
            cleaned,
            cookies_file=cookies_file,
            whisper_model=whisper_model,
            stop=stop,
            log=log,
        )
    except Cancelled:
        raise
    except Exception as extract_err:
        if yt_link and gem_key:
            if log:
                log(f'yt-dlp không tải được trực tiếp ({extract_err}). Tự động chuyển sang Gemini đọc trực tiếp link YouTube…')
            if progress:
                progress(38.0, 'YouTube hạn chế tải cục bộ · Đang dùng Gemini đọc trực tiếp link YouTube…')
            return generate_storyboard_from_youtube_gemini(
                cleaned,
                scene_count=scene_count,
                visual_style=visual_style,
                aspect_ratio=aspect_ratio,
                target_duration=target_duration,
                native_voice=native_voice,
                llm_model=gem_model,
                llm_api_key=gem_key,
                stop=stop,
                log=log,
            )
        if yt_link and not gem_key:
            raise RuntimeError(
                f'{extract_err} (Mẹo: Nhập Gemini API Key miễn phí tại "AI & Xuất Video → Bộ dịch AI" '
                'để AI đọc trực tiếp link YouTube mà không cần cookies.txt!)'
            ) from extract_err
        raise

    if progress:
        progress(52.0, f'AI Đạo diễn đang biên đạo chuẩn 10 mục cho "{title[:42]}"…')
    chars, scenes = generate_storyboard_from_script(
        transcript,
        title=title,
        scene_count=scene_count,
        visual_style=visual_style,
        aspect_ratio=aspect_ratio,
        target_duration=target_duration,
        native_voice=native_voice,
        llm_provider=llm_provider,
        llm_model=llm_model,
        llm_base_url=llm_base_url,
        llm_api_key=llm_api_key,
        stop=stop,
        log=log,
    )
    return title, chars, scenes


def enhance_scenes_with_director_ai(
    characters: str,
    scenes: list[SceneCard],
    *,
    indices: list[int] | None = None,
    visual_style: str = 'cinematic',
    aspect_ratio: str = '16:9',
    target_duration: int = 8,
    native_voice: bool = True,
    llm_provider: str = 'gemini',
    llm_model: str = '',
    llm_base_url: str = '',
    llm_api_key: str = '',
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
) -> tuple[str, list[SceneCard]]:
    """Upgrade existing rough/static storyboard scenes into full 10-Section Cinema Director Prompts with quality self-audit."""
    if not scenes:
        raise ValueError('Chưa có cảnh nào trên Storyboard để nâng cấp.')
    target_idxs = (
        [i for i in indices if 0 <= i < len(scenes)]
        if indices is not None
        else list(range(len(scenes)))
    )
    if not target_idxs:
        raise ValueError('Không tìm thấy cảnh hợp lệ để nâng cấp.')
    prov = (llm_provider or 'gemini').strip().lower()
    if prov == 'marian':
        raise RuntimeError('Cần cấu hình Gemini, Groq/OpenAI hoặc Ollama trong "AI & Xuất Video → Bộ dịch AI" để chuốt kịch bản Đạo diễn.')

    dur = max(4, min(30, int(target_duration or 8)))
    rubric = _director_core_rubric(visual_style, aspect_ratio, dur, native_voice=native_voice)
    sys_p = (
        f'{rubric}\n\n'
        'NHIỆM VỤ NÂNG CẤP & KIỂM ĐỊNH KỊCH BẢN CÓ SẴN:\n'
        '1. Giữ nguyên ĐÚNG số lượng, thứ tự và nội dung cốt lõi của các cảnh được gửi vào (trả về đúng "index" tương ứng).\n'
        '2. Giữ nguyên văn ý nghĩa & lời thoại tiếng Việt gốc (không tự ý bóp méo kịch bản); chỉ chỉnh lại cấu trúc, '
        '4 lớp chuyển động thật, chỉ đạo máy quay, nhất quán nhân vật/môi trường, đồng bộ khẩu hình vs thuyết minh ngoài khung hình, '
        'chuyển cảnh và kiểm định đủ 11 tiêu chí.\n'
        '3. Chuẩn hóa "characters_description" theo mẫu mỗi nhân vật 1 dòng (kèm giọng nhất quán) + "Environment & Era:" + "Narrator Voice:" + "Visual style:".\n'
        '4. MỖI cảnh trả về trường "prompt" ĐẦY ĐỦ 10 MỤC từ "1. Scene Context:" đến "10. Technical Specifications:".\n'
        '5. Chỉ xuất DUY NHẤT JSON hợp lệ:\n'
        '{"characters_description": "...", "scenes": [{"index": 0, "title": "...", "prompt": "1. Scene Context: ...\\n...\\n10. Technical Specifications: ...", '
        '"narration": "...", "voice_direction": "...", "duration": 8}]}'
    )
    # Include neighbor titles for continuity context (Section 5 & Section 8!)
    usr_payload = {
        'characters_description': (characters or '').strip(),
        'all_scene_titles': [f'{i + 1}. {s.title}' for i, s in enumerate(scenes)],
        'scenes_to_upgrade': [
            {
                'index': idx,
                'title': scenes[idx].title,
                'prompt': scenes[idx].prompt,
                'narration': scenes[idx].narration,
                'voice_direction': getattr(scenes[idx], 'voice_direction', ''),
                'duration': int(scenes[idx].duration or dur),
                'prev_scene_summary': scenes[idx - 1].title if idx > 0 else 'Opening scene',
                'next_scene_summary': scenes[idx + 1].title if idx + 1 < len(scenes) else 'Closing scene',
            }
            for idx in target_idxs
        ],
    }
    usr_p = (
        'Hãy rà soát, kiểm định 11 tiêu chí và nâng cấp các cảnh sau lên đúng chuẩn Prompt Đạo diễn 10 mục:\n'
        + json.dumps(usr_payload, ensure_ascii=False)
    )
    ev = stop or Event()
    if log:
        log(f'AI Đạo diễn ({prov}) · Đang kiểm định & nâng cấp {len(target_idxs)} cảnh lên chuẩn 10 mục…')
    if prov == 'gemini':
        raw, used = _call_gemini(sys_p, usr_p, llm_model, llm_api_key, ev, log, timeout=120, thinking_level='low')
    elif prov == 'openai':
        raw, used = _call_openai_compat(sys_p, usr_p, llm_model, llm_base_url, llm_api_key, ev, log, timeout=120)
    elif prov == 'ollama':
        raw, used = _call_ollama(sys_p, usr_p, llm_model, llm_base_url, ev, log, timeout=150)
    else:
        raise RuntimeError(f'Bộ AI không được hỗ trợ: {prov}')

    text = _extract_json_text(raw)
    data = _loads_lenient_json(text)
    if not isinstance(data, dict):
        s_i, e_i = text.find('{'), text.rfind('}')
        if 0 <= s_i < e_i:
            data = _loads_lenient_json(text[s_i:e_i + 1])
    if not isinstance(data, dict) or not isinstance(data.get('scenes'), list):
        raise RuntimeError('AI không trả về kịch bản nâng cấp hợp lệ. Hãy thử lại.')

    new_chars = str(data.get('characters_description') or data.get('characters') or '').strip() or characters
    updated = [SceneCard.from_dict(s.to_dict()) for s in scenes]
    by_idx = {}
    for pos, item in enumerate(data['scenes']):
        if not isinstance(item, dict):
            continue
        idx_val = item.get('index')
        if isinstance(idx_val, int) and idx_val in target_idxs:
            by_idx[idx_val] = item
        elif pos < len(target_idxs):
            by_idx[target_idxs[pos]] = item

    changed = 0
    passed_cnt = 0
    total_score = 0
    for idx in target_idxs:
        item = by_idx.get(idx)
        if not item:
            continue
        p_txt = _coerce_prompt_field(item)
        if p_txt:
            updated[idx].prompt = p_txt
            changed += 1
        t_txt = str(item.get('title') or '').strip()
        if t_txt:
            updated[idx].title = t_txt if _SCENE_HEADER_RE.match(t_txt) else f'SCENE {idx + 1}: {t_txt}'
        n_txt = str(item.get('narration') or '').strip()
        if n_txt:
            updated[idx].narration = n_txt
        v_txt = str(item.get('voice_direction') or item.get('audio_direction') or '').strip()
        if v_txt:
            updated[idx].voice_direction = v_txt
        try:
            d_val = int(item.get('duration') or updated[idx].duration or dur)
            if 3 <= d_val <= 30:
                updated[idx].duration = d_val
        except (TypeError, ValueError):
            pass
        if native_voice and updated[idx].narration:
            est_sec = estimate_vietnamese_speech_seconds(updated[idx].narration)
            if est_sec > updated[idx].duration + 1.2:
                updated[idx].duration = min(30, max(updated[idx].duration, int(round(est_sec + 0.8))))
        audit = audit_director_prompt(
            updated[idx].prompt, narration=updated[idx].narration, duration=updated[idx].duration, include_voice=native_voice,
        )
        total_score += audit['score']
        if audit['passed']:
            passed_cnt += 1

    if not changed:
        raise RuntimeError('Không nhận được nội dung cảnh nâng cấp từ AI.')
    if log:
        avg_score = round(total_score / max(1, changed))
        log(
            f'✓ AI Đạo diễn ({used}) đã nâng cấp {changed} cảnh chuẩn 10 mục · '
            f'Kiểm định: {passed_cnt}/{changed} đạt chuẩn (TB {avg_score}/100)!'
        )
    return new_chars, updated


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
    dur = max(3, min(30, int(duration)))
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
        elif prov == 'vieneu':
            handle = load_vieneu_voice(
                tts_opts.get('tts_voice', ''),
                mode=normalize_vieneu_mode(tts_opts.get('vieneu_mode')),
                stage=log or (lambda *_: None),
            )
            try:
                frames = synthesize_vieneu_voice(handle, text, wav_path, speed=speed)
            finally:
                close_vieneu_voice(handle)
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
        concat_lines = [f"file '{p.name}'" for p in norm_files]
        concat_list.write_text('\n'.join(concat_lines), encoding='utf-8')

        staged = output_mp4.with_suffix('.merging.mp4')
        try:
            rc, out = _run_subprocess_checked(
                [
                    ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                    '-f', 'concat', '-safe', '0', '-i', concat_list.name,
                    '-c', 'copy', '-movflags', '+faststart', str(staged.resolve()),
                ],
                env=env, stop=stop, timeout=180, cwd=tmp_dir,
            )
            if rc != 0 or not staged.is_file() or staged.stat().st_size == 0:
                raise RuntimeError(f'FFmpeg không ghép được video: {out[-500:]}')
            staged.replace(output_mp4)
        finally:
            staged.unlink(missing_ok=True)
    if log:
        log(f'Đã ghép hoàn chỉnh {len(valid)} cảnh → {output_mp4}')
    return output_mp4


def probe_video_clip(ffprobe: str, clip: Path, env: dict[str, str]) -> dict:
    """Validate a video file via ffprobe and return video/audio presence, dimensions, and duration."""
    clip = Path(clip)
    if not clip.is_file() or clip.stat().st_size == 0:
        raise RuntimeError(f'Tệp video không tồn tại hoặc rỗng (0 KB): {clip.name}')
    no_win = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
    probe = subprocess.run(
        [ffprobe, '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(clip)],
        capture_output=True, text=True, timeout=30, creationflags=no_win, env=env,
    )
    if probe.returncode != 0:
        detail = (probe.stderr or probe.stdout or '').strip()[-300:]
        raise RuntimeError(f'Tệp video "{clip.name}" bị hỏng hoặc chưa tải xong ({detail or "ffprobe error"}).')
    try:
        info = json.loads(probe.stdout)
    except ValueError as exc:
        raise RuntimeError(f'Không đọc được thông tin tệp video "{clip.name}".') from exc

    streams = info.get('streams') or []
    v_streams = [s for s in streams if isinstance(s, dict) and s.get('codec_type') == 'video']
    a_streams = [s for s in streams if isinstance(s, dict) and s.get('codec_type') == 'audio']
    if not v_streams:
        raise RuntimeError(f'Tệp "{clip.name}" không chứa luồng hình ảnh video hợp lệ.')

    dur = 0.0
    for candidate in (
        (info.get('format') or {}).get('duration'),
        v_streams[0].get('duration'),
        a_streams[0].get('duration') if a_streams else None,
    ):
        try:
            val = float(candidate)
            if val > 0.05:
                dur = val
                break
        except (TypeError, ValueError):
            continue
    if dur <= 0.05:
        raise RuntimeError(f'Tệp video "{clip.name}" có thời lượng bằng 0 hoặc bị lỗi cấu trúc.')
    return {
        'has_video': True,
        'has_audio': bool(a_streams),
        'duration': dur,
        'width': int(v_streams[0].get('width') or 0),
        'height': int(v_streams[0].get('height') or 0),
    }


def _split_narration_for_subtitles(
    text: str,
    start_sec: float,
    end_sec: float,
    *,
    max_chars: int = 58,
) -> list[Segment]:
    """Split a scene's Vietnamese narration into clean, readable, proportionally timed subtitle cues."""
    cleaned = re.sub(r'\s+', ' ', (text or '')).strip()
    if not cleaned or end_sec <= start_sec + 0.05:
        return []

    # 1. Split by sentence boundaries first
    raw_parts = [p.strip() for p in re.split(r'(?<=[.!?。！？;:])\s+', cleaned) if p.strip()]
    chunks: list[str] = []
    for part in raw_parts:
        if len(part) <= max_chars:
            chunks.append(part)
            continue
        # 2. Split long sentences by comma clauses
        sub_parts = [s.strip() for s in re.split(r'(?<=[,，—–])\s+', part) if s.strip()]
        buf = ''
        for sp in sub_parts:
            if not buf:
                buf = sp
            elif len(buf) + 1 + len(sp) <= max_chars:
                buf = f'{buf} {sp}'
            else:
                chunks.append(buf)
                buf = sp
        if buf:
            chunks.append(buf)

    # 3. Hard word-wrap any remaining oversized chunk
    final_chunks: list[str] = []
    for ch in chunks:
        if len(ch) <= max_chars:
            final_chunks.append(ch)
            continue
        words = ch.split()
        cur = ''
        for w in words:
            if not cur:
                cur = w
            elif len(cur) + 1 + len(w) <= max_chars:
                cur = f'{cur} {w}'
            else:
                final_chunks.append(cur)
                cur = w
        if cur:
            final_chunks.append(cur)

    if not final_chunks:
        return []

    span = max(0.25, end_sec - start_sec)
    weights = [max(1, len(c)) for c in final_chunks]
    total_w = sum(weights)
    rows: list[Segment] = []
    cursor = start_sec
    for idx, (chunk, w) in enumerate(zip(final_chunks, weights)):
        c_end = end_sec if idx == len(final_chunks) - 1 else min(end_sec, cursor + span * (w / total_w))
        if c_end - cursor < 0.15 and idx < len(final_chunks) - 1:
            c_end = min(end_sec, cursor + 0.15)
        rows.append(Segment(start=round(cursor, 3), end=round(max(cursor + 0.1, c_end), 3), zh='', vi=chunk))
        cursor = c_end
    return rows


def _wav_duration_seconds(path: Path) -> float:
    try:
        with wave.open(str(path), 'rb') as wf:
            rate = wf.getframerate()
            frames = wf.getnframes()
            return (frames / rate) if rate > 0 and frames > 0 else 0.0
    except (OSError, wave.Error):
        return 0.0


def _synthesize_narration_wav(
    text: str,
    wav_path: Path,
    *,
    tts_opts: dict | None,
    stop: Event,
    log: Callable[[str], None] | None,
    piper_cache: dict,
    edge_state: dict,
    vieneu_cache: dict | None = None,
) -> float:
    """Synthesize Vietnamese narration WAV with Piper/VieNeu caching and automatic Edge -> Piper failover."""
    cleaned = (text or '').strip()
    if not cleaned or not tts_opts:
        return 0.0
    prov = tts_opts.get('tts_provider', 'piper')
    speed = float(tts_opts.get('voice_speed', 1.0))

    def _run_piper() -> float:
        key = tts_opts.get('voice') or _pl.DEFAULT_VOICE
        spk = int(tts_opts.get('speaker_id', 0))
        cache_key = (key, spk)
        if cache_key not in piper_cache:
            piper_cache[cache_key] = load_voice(key, spk, log or (lambda *_: None))
        frames = synthesize_voice(piper_cache[cache_key], spk, cleaned, wav_path, speed=speed)
        return _wav_duration_seconds(wav_path) if frames and wav_path.is_file() else 0.0

    if prov == 'piper':
        return _run_piper()

    if prov == 'vieneu':
        v_id = str(tts_opts.get('tts_voice') or '')
        v_mode = normalize_vieneu_mode(tts_opts.get('vieneu_mode'))
        cache_key = (v_id, v_mode)
        if vieneu_cache is not None:
            if cache_key not in vieneu_cache:
                vieneu_cache[cache_key] = load_vieneu_voice(v_id, mode=v_mode, stage=log or (lambda *_: None))
            frames = synthesize_vieneu_voice(vieneu_cache[cache_key], cleaned, wav_path, speed=speed)
            return _wav_duration_seconds(wav_path) if frames and wav_path.is_file() else 0.0
        handle = load_vieneu_voice(v_id, mode=v_mode, stage=log or (lambda *_: None))
        try:
            frames = synthesize_vieneu_voice(handle, cleaned, wav_path, speed=speed)
            return _wav_duration_seconds(wav_path) if frames and wav_path.is_file() else 0.0
        finally:
            close_vieneu_voice(handle)

    try:
        frames = synthesize_online_voice(
            prov,
            tts_opts.get('tts_voice', ''),
            cleaned,
            wav_path,
            speed=speed,
            pitch=int(tts_opts.get('tts_pitch', 0)),
            api_key=str(tts_opts.get('tts_api_key', '')),
            stop=stop,
            log=log,
            allow_skip=True,
            edge_state=edge_state,
        )
        dur = _wav_duration_seconds(wav_path) if frames and wav_path.is_file() else 0.0
        if dur > 0.05:
            return dur
        return 0.0
    except Cancelled:
        raise
    except Exception as exc:
        if prov == 'edge':
            if log:
                log(f'Cảnh báo: Edge Neural tạm lỗi ({exc}) → tự động dự phòng sang giọng Piper Offline…')
            return _run_piper()
        raise


def merge_storyboard_video(
    scenes: list[SceneCard],
    output_mp4: Path,
    *,
    aspect_ratio: str = '16:9',
    resolution: str = '720p',
    hw_encode: bool = True,
    add_narration: bool = True,
    burn_subtitles: bool = True,
    orig_audio_vol: float = 0.25,
    tts_opts: dict | None = None,
    stop: Event | None = None,
    log: Callable[[str], None] | None = None,
    progress: Callable[[float], None] | None = None,
) -> dict:
    """Non-destructive post-production pipeline for Muse.ai / Google Flow / Hybrid storyboard clips.

    Never modifies original source video files.
    - Probes and validates every clip before encoding (clear scene-level error on corrupt downloads).
    - Synthesizes Vietnamese TTS voiceover (with automatic Edge -> Piper failover and cached VieNeu cloning).
    - Smartly fits clip duration (up to 1.18x gentle speech speedup, or tpad last-frame hold) so NO word is cut off.
    - Ducks original clip audio cleanly (preserving muse.ai/Flow ambience behind Vietnamese narration).
    - Burns crisp Vietnamese subtitles using relative ASCII paths (Windows libass-safe) and saves subtitle_vi.srt.
    - Concatenates all scenes into one uniform MP4 with +faststart.
    """
    ev = stop or Event()
    ready: list[tuple[int, SceneCard, Path]] = []
    for idx, card in enumerate(scenes, 1):
        vp = Path(card.video_path) if card.video_path else None
        if vp and vp.is_file() and vp.stat().st_size > 0:
            ready.append((idx, card, vp.resolve()))
    if not ready:
        raise ValueError('Chưa có cảnh nào được nạp hoặc tạo video để ghép.')

    output_mp4 = Path(output_mp4)
    output_mp4.parent.mkdir(parents=True, exist_ok=True)
    orig_vol = max(0.0, min(1.0, float(orig_audio_vol)))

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
    sub_style = _subtitle_style(tw, th, 0)
    max_sub_chars = 40 if is_portrait else 62
    if log:
        extras = []
        if add_narration:
            extras.append('lồng tiếng Việt')
        if burn_subtitles:
            extras.append('phụ đề cứng')
        extra_str = (' + ' + ' + '.join(extras)) if extras else ''
        log(f'Hậu kỳ FFmpeg ({enc_label}) · Đang xử lý {len(ready)} cảnh ({tw}×{th}{extra_str})…')

    piper_cache: dict = {}
    edge_state: dict = {}
    vieneu_cache: dict = {}
    all_srt_rows: list[Segment] = []
    timeline_offset = 0.0

    try:
        with tempfile.TemporaryDirectory(prefix='DoRa-post-') as tmp:
            tmp_dir = Path(tmp)
            norm_files: list[Path] = []
            total = len(ready)

            for step_i, (scene_num, card, clip_path) in enumerate(ready, 1):
                if ev.is_set():
                    raise Cancelled('Đã dừng theo yêu cầu.')
                try:
                    meta = probe_video_clip(ffprobe, clip_path, env)
                except Exception as exc:
                    raise RuntimeError(f'Cảnh #{scene_num}: {exc}') from exc

                clip_dur = meta['duration']
                has_audio = meta['has_audio']
                narr_text = (card.narration or '').strip()

                wav_path = tmp_dir / f'vo_{step_i:03d}.wav'
                voice_dur = 0.0
                if add_narration and narr_text and tts_opts:
                    if log:
                        log(f'Cảnh #{scene_num}/{len(scenes)} · Tạo giọng đọc Việt…')
                    voice_dur = _synthesize_narration_wav(
                        narr_text, wav_path,
                        tts_opts=tts_opts, stop=ev, log=log,
                        piper_cache=piper_cache, edge_state=edge_state,
                        vieneu_cache=vieneu_cache,
                    )

                # Smart Auto-Fit: keep video natural and NEVER chop off Vietnamese narration!
                atempo = 1.0
                pad_sec = 0.0
                target_dur = clip_dur
                if voice_dur > 0.05:
                    if voice_dur <= clip_dur:
                        target_dur = clip_dur
                    elif clip_dur >= 1.0 and voice_dur <= clip_dur * 1.18:
                        atempo = max(1.0, min(1.18, voice_dur / max(0.5, clip_dur - 0.08)))
                        eff_voice = voice_dur / atempo
                        if eff_voice > clip_dur:
                            pad_sec = eff_voice - clip_dur + 0.15
                            target_dur = clip_dur + pad_sec
                        else:
                            target_dur = clip_dur
                    else:
                        atempo = 1.15
                        eff_voice = voice_dur / atempo
                        pad_sec = max(0.0, eff_voice - clip_dur + 0.35)
                        target_dur = clip_dur + pad_sec
                        if log:
                            log(f'Cảnh #{scene_num}: lời đọc ({voice_dur:.1f}s) dài hơn clip ({clip_dur:.1f}s) → tự kéo êm khung cuối thêm {pad_sec:.1f}s để không bị cắt lời.')

                # Video filter chain
                vf_parts = [
                    f'scale={tw}:{th}:force_original_aspect_ratio=decrease:force_divisible_by=2',
                    f'pad={tw}:{th}:(ow-iw)/2:(oh-ih)/2',
                    'setsar=1',
                    'fps=24',
                ]
                if pad_sec > 0.02:
                    vf_parts.append(f'tpad=stop_mode=clone:stop_duration={pad_sec:.3f}')

                local_cues: list[Segment] = []
                if narr_text:
                    sub_span = (voice_dur / atempo) if voice_dur > 0.05 else target_dur
                    sub_start = 0.08 if sub_span > 0.4 else 0.0
                    sub_end = max(sub_start + 0.2, min(target_dur - 0.05, sub_start + sub_span))
                    local_cues = _split_narration_for_subtitles(narr_text, sub_start, sub_end, max_chars=max_sub_chars)

                if burn_subtitles and local_cues:
                    clip_srt_name = f'sub_{step_i:03d}.srt'
                    write_srt(tmp_dir / clip_srt_name, local_cues, 'vi')
                    vf_parts.append(f"subtitles={clip_srt_name}:force_style='{sub_style}'")

                vf_parts.append('format=yuv420p')
                vf_str = ','.join(vf_parts)
                norm_path = tmp_dir / f'clip_{step_i:03d}.mp4'

                def _build_scene_cmd(v_enc: list[str]) -> list[str]:
                    base = [ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y', '-i', str(clip_path)]
                    vo_filter = f'atempo={atempo:.4f},' if atempo > 1.005 else ''
                    if voice_dur > 0.05 and wav_path.is_file():
                        base.extend(['-i', str(wav_path)])
                        if has_audio and orig_vol > 0.01:
                            # Trim BOTH streams to finite target_dur before amix to prevent infinite apad hangs.
                            fc = (
                                f'[0:v]{vf_str}[v];'
                                f'[0:a]aformat=sample_rates=44100:channel_layouts=stereo,volume={orig_vol:.2f},'
                                f'apad,atrim=0:{target_dur:.3f},asetpts=PTS-STARTPTS[bg];'
                                f'[1:a]{vo_filter}aformat=sample_rates=44100:channel_layouts=stereo,volume=1.0,'
                                f'apad,atrim=0:{target_dur:.3f},asetpts=PTS-STARTPTS[vo];'
                                f'[bg][vo]amix=inputs=2:duration=longest:normalize=0,alimiter=limit=0.95[a]'
                            )
                        else:
                            fc = (
                                f'[0:v]{vf_str}[v];'
                                f'[1:a]{vo_filter}aformat=sample_rates=44100:channel_layouts=stereo,volume=1.0,'
                                f'apad,atrim=0:{target_dur:.3f},asetpts=PTS-STARTPTS[a]'
                            )
                        return [
                            *base, '-filter_complex', fc, '-map', '[v]', '-map', '[a]',
                            '-t', f'{target_dur:.3f}', *v_enc,
                            '-c:a', 'aac', '-ar', '44100', '-ac', '2', '-b:a', '192k',
                            '-movflags', '+faststart', str(norm_path),
                        ]
                    if has_audio and orig_vol > 0.01:
                        fc = (
                            f'[0:v]{vf_str}[v];'
                            f'[0:a]aformat=sample_rates=44100:channel_layouts=stereo,'
                            f'apad,atrim=0:{target_dur:.3f},asetpts=PTS-STARTPTS[a]'
                        )
                        return [
                            *base, '-filter_complex', fc, '-map', '[v]', '-map', '[a]',
                            '-t', f'{target_dur:.3f}', *v_enc,
                            '-c:a', 'aac', '-ar', '44100', '-ac', '2', '-b:a', '192k',
                            '-movflags', '+faststart', str(norm_path),
                        ]
                    return [
                        *base,
                        '-f', 'lavfi', '-i', 'anullsrc=channel_layout=stereo:sample_rate=44100',
                        '-vf', vf_str, '-map', '0:v:0', '-map', '1:a:0',
                        '-t', f'{target_dur:.3f}', *v_enc,
                        '-c:a', 'aac', '-ar', '44100', '-ac', '2', '-b:a', '192k',
                        '-movflags', '+faststart', str(norm_path),
                    ]

                rc, out = _run_subprocess_checked(_build_scene_cmd(enc_args), env=env, stop=ev, timeout=240, cwd=tmp_dir)
                if rc != 0 and enc_label != _CPU_VIDEO_ENCODER[0]:
                    enc_label, enc_args = _CPU_VIDEO_ENCODER[0], list(_CPU_VIDEO_ENCODER[1])
                    rc, out = _run_subprocess_checked(_build_scene_cmd(enc_args), env=env, stop=ev, timeout=240, cwd=tmp_dir)
                if rc != 0 or not norm_path.is_file() or norm_path.stat().st_size == 0:
                    raise RuntimeError(f'Không xử lý được cảnh #{scene_num} ({clip_path.name}): {out[-500:]}')

                norm_meta = probe_video_clip(ffprobe, norm_path, env)
                actual_dur = norm_meta['duration']
                for cue in local_cues:
                    all_srt_rows.append(Segment(
                        start=round(timeline_offset + cue.start, 3),
                        end=round(timeline_offset + min(actual_dur, cue.end), 3),
                        zh='',
                        vi=cue.vi,
                    ))
                timeline_offset += actual_dur
                norm_files.append(norm_path)
                if progress:
                    progress(10.0 + 78.0 * (step_i / total))

            staged = output_mp4.with_suffix('.merging.mp4')
            try:
                if len(norm_files) == 1:
                    shutil.copy2(norm_files[0], staged)
                else:
                    concat_list = tmp_dir / 'concat.txt'
                    concat_list.write_text('\n'.join(f"file '{p.name}'" for p in norm_files), encoding='utf-8')
                    rc, out = _run_subprocess_checked(
                        [
                            ffmpeg, '-hide_banner', '-loglevel', 'error', '-nostdin', '-y',
                            '-f', 'concat', '-safe', '0', '-i', concat_list.name,
                            '-c', 'copy', '-movflags', '+faststart', str(staged.resolve()),
                        ],
                        env=env, stop=ev, timeout=240, cwd=tmp_dir,
                    )
                    if rc != 0 or not staged.is_file() or staged.stat().st_size == 0:
                        raise RuntimeError(f'FFmpeg không ghép được video hoàn chỉnh: {out[-500:]}')
                staged.replace(output_mp4)
            finally:
                staged.unlink(missing_ok=True)
    finally:
        for h in vieneu_cache.values():
            close_vieneu_voice(h)

    srt_path: Path | None = None
    if all_srt_rows:
        srt_path = output_mp4.parent / 'subtitle_vi.srt'
        write_srt(srt_path, all_srt_rows, 'vi')
    if progress:
        progress(100.0)
    if log:
        srt_note = f' + phụ đề {srt_path.name}' if srt_path else ''
        log(f'✓ Đã xuất hoàn chỉnh {len(ready)} cảnh ({timeline_offset:.1f}s) → {output_mp4}{srt_note}')
    return {
        'video': output_mp4,
        'srt': srt_path,
        'duration': round(timeline_offset, 2),
        'scene_count': len(ready),
    }

