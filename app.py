from __future__ import annotations
import json, os, sqlite3, subprocess, sys, tempfile, threading, time, traceback, webbrowser
from contextlib import closing, contextmanager
from collections import deque
from pathlib import Path
from tkinter import (
    Tk, Toplevel, TclError, StringVar, BooleanVar, DoubleVar, IntVar,
    Text, Frame, Label, Entry, Canvas, END, messagebox, filedialog, simpledialog, ttk,
)
from pipeline import (
    AUDIO_IMPORT_EXTS, CUSTOM_VOICE_PREFIX, Config, Cancelled, DATA,
    DEFAULT_VIENEU_MODE, DEFAULT_VOICE_PITCH, MUSIC_MODES, MUSIC_MODE_LABELS, PROVIDER_DEFAULTS,
    Pipeline, Segment, TRANSLATION_STYLES, TRANSLATOR_LABELS, TRANSLATOR_PROVIDERS,
    TTS_PROVIDERS, TTS_PROVIDER_DEFAULTS, TTS_PROVIDER_LABELS, TTS_VOICES_BY_PROVIDER,
    VIENEU_MODES, VOICES, VOICE_PITCHES, VOICE_SPEEDS, WindowsMicRecorder,
    delete_custom_voice, delete_series_memory, enroll_custom_voice, extract_source,
    get_vieneu_voice_choices, list_series_names, load_settings,
    normalize_vieneu_mode, normalize_voice_pitch, normalize_voice_speed,
    save_settings, select_online_voice, select_voice, test_translator_connection, tool,
)
from supervisor import VideoJob
from t2v import (
    SAMPLE_PROMPT_TEMPLATE, SceneCard, StoryboardProject,
    T2V_ASPECT_RATIOS, T2V_DURATIONS, T2V_GUIDE_TEXT, T2V_PROVIDERS, T2V_PROVIDER_DEFAULTS,
    T2V_PROVIDER_LABELS, T2V_RESOLUTIONS, T2V_SCENE_COUNTS, T2V_VISUAL_STYLES, T2V_WEB_SITES,
    export_clean_prompts_txt, export_prompt_txt, extract_script_from_source,
    format_scene_prompt_for_web, generate_scene_video, generate_storyboard_from_script,
    load_t2v_project, load_t2v_settings, match_clips_to_scenes, merge_scene_videos,
    merge_storyboard_video, parse_prompt_txt, save_t2v_project, save_t2v_settings,
)
from updater import apply_code_patch, check_for_update, download_installer, launch_installer, relaunch_app
from version import APP_VERSION


THEME = {
    'bg': '#0B1120',
    'header': '#0F172A',
    'card': '#111827',
    'card_alt': '#162033',
    'border': '#1F2937',
    'border_focus': '#38BDF8',
    'input_bg': '#090E1A',
    'input_border': '#263248',
    'text': '#F1F5F9',
    'muted': '#94A3B8',
    'dim': '#64748B',
    'accent': '#2563EB',
    'accent_hover': '#3B82F6',
    'accent_soft': '#172554',
    'cyan': '#38BDF8',
    'success': '#10B981',
    'success_soft': '#064E3B',
    'warning': '#F59E0B',
    'warning_hover': '#FBBF24',
    'danger': '#DC2626',
    'danger_hover': '#EF4444',
    'btn': '#1E293B',
    'btn_hover': '#2B3B55',
    'btn_disabled_bg': '#151E2E',
    'btn_disabled_fg': '#475569',
}

UI_FONT = 'Segoe UI' if sys.platform == 'win32' else 'DejaVu Sans'
MONO_FONT = 'Cascadia Mono' if sys.platform == 'win32' else 'DejaVu Sans Mono'
PLACEHOLDER_TEXT = (
    'Dán link YouTube, Douyin, TikTok... (mỗi dòng 1 link)\n'
    'hoặc bấm "+ Thêm file" để chọn video có sẵn trên máy.'
)
PIPELINE_STEPS = ('Tải video', 'Nhận diện', 'Dịch Việt', 'Lồng tiếng', 'Xuất MP4')


def _enable_windows_polish(window: Tk | None = None):
    if sys.platform != 'win32':
        return
    try:
        import ctypes
        if window is None:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except Exception:
                ctypes.windll.user32.SetProcessDPIAware()
            return
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        value = ctypes.c_int(1)
        for attr in (20, 19):
            ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(value), ctypes.sizeof(value))
    except Exception:
        pass


def _round_rect(canvas: Canvas, x1, y1, x2, y2, radius=10, **kwargs):
    r = max(1, min(radius, (x2 - x1) / 2, (y2 - y1) / 2))
    points = (
        x1 + r, y1,
        x2 - r, y1,
        x2, y1, x2, y1 + r,
        x2, y2 - r,
        x2, y2, x2 - r, y2,
        x1 + r, y2,
        x1, y2, x1, y2 - r,
        x1, y1 + r,
        x1, y1, x1 + r, y1,
    )
    return canvas.create_polygon(points, smooth=True, splinesteps=24, **kwargs)


class ModernButton(Canvas):
    """Flat rounded button compatible with ttk.Button.configure(state=..., text=...)."""
    def __init__(
        self, master, text='', command=None, *,
        bg_color=THEME['btn'], hover_color=THEME['btn_hover'],
        fg_color=THEME['text'], border_color='',
        font=(UI_FONT, 10, 'bold'), width=120, height=36, radius=9,
        state='normal', parent_bg=None,
    ):
        bg = parent_bg or master.cget('bg')
        super().__init__(master, width=width, height=height, bg=bg, highlightthickness=0, bd=0)
        self._text = text
        self._command = command
        self._bg_color = bg_color
        self._hover_color = hover_color
        self._fg_color = fg_color
        self._border_color = border_color
        self._font = font
        self._radius = radius
        self._state = state
        self._hover = False
        self._pressed = False
        self.bind('<Configure>', lambda e: self._draw())
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
        self.bind('<ButtonPress-1>', self._on_press)
        self.bind('<ButtonRelease-1>', self._on_release)
        self._sync_cursor()
        self._draw()

    def _sync_cursor(self):
        super().configure(cursor='hand2' if self._state == 'normal' else 'arrow')

    def _draw(self):
        self.delete('all')
        w = max(2, self.winfo_width() if self.winfo_width() > 1 else int(self['width']))
        h = max(2, self.winfo_height() if self.winfo_height() > 1 else int(self['height']))
        if self._state != 'normal':
            fill = THEME['btn_disabled_bg']
            fg = THEME['btn_disabled_fg']
            outline = THEME['border']
        else:
            fill = self._hover_color if self._hover else self._bg_color
            fg = self._fg_color
            outline = self._border_color or fill
        _round_rect(self, 1, 1, w - 1, h - 1, radius=self._radius, fill=fill, outline=outline, width=1)
        self.create_text(w / 2, h / 2, text=self._text, fill=fg, font=self._font, justify='center')

    def _on_enter(self, _):
        if self._state == 'normal':
            self._hover = True
            self._draw()

    def _on_leave(self, _):
        self._hover = False
        self._pressed = False
        self._draw()

    def _on_press(self, _):
        if self._state == 'normal':
            self._pressed = True

    def _on_release(self, event):
        was_pressed = self._pressed
        self._pressed = False
        if was_pressed and self._state == 'normal' and self._command:
            w, h = self.winfo_width(), self.winfo_height()
            if 0 <= event.x <= w and 0 <= event.y <= h:
                self._command()

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, dict):
            kw = {**cnf, **kw}
        redraw = False
        if 'state' in kw:
            self._state = kw.pop('state')
            self._sync_cursor()
            redraw = True
        if 'text' in kw:
            self._text = kw.pop('text')
            redraw = True
        if 'bg_color' in kw:
            self._bg_color = kw.pop('bg_color')
            redraw = True
        if 'hover_color' in kw:
            self._hover_color = kw.pop('hover_color')
            redraw = True
        if 'fg_color' in kw:
            self._fg_color = kw.pop('fg_color')
            redraw = True
        if 'border_color' in kw:
            self._border_color = kw.pop('border_color')
            redraw = True
        if kw:
            super().configure(**kw)
        if redraw:
            self._draw()

    def invoke(self):
        if self._state == 'normal' and self._command:
            return self._command()
        return None

    def instate(self, statespec):
        for flag in statespec:
            if flag == 'disabled' and self._state == 'normal':
                return False
            if flag == '!disabled' and self._state != 'normal':
                return False
        return True

    config = configure


class ToggleSwitch(Canvas):
    """Smooth modern pill toggle bound to a Tkinter BooleanVar."""
    def __init__(self, master, variable: BooleanVar, *, active_color=THEME['success'], parent_bg=None):
        bg = parent_bg or master.cget('bg')
        super().__init__(master, width=44, height=24, bg=bg, highlightthickness=0, bd=0, cursor='hand2')
        self.var = variable
        self.active_color = active_color
        self.bind('<Button-1>', lambda e: self.toggle())
        self.var.trace_add('write', lambda *_: self._draw())
        self._draw()

    def toggle(self):
        self.var.set(not self.var.get())

    def _draw(self):
        self.delete('all')
        on = bool(self.var.get())
        track = self.active_color if on else '#334155'
        _round_rect(self, 1, 2, 43, 22, radius=10, fill=track, outline='')
        cx = 32 if on else 12
        self.create_oval(cx - 8, 4, cx + 8, 20, fill='#FFFFFF', outline='')


class ModernSlider(Canvas):
    """Slim flat slider bound to a DoubleVar or IntVar."""
    def __init__(
        self, master, variable: DoubleVar | IntVar, *,
        from_=0, to=100, integer=False, accent=THEME['cyan'], parent_bg=None, height=24,
    ):
        bg = parent_bg or master.cget('bg')
        super().__init__(master, width=1, height=height, bg=bg, highlightthickness=0, bd=0, cursor='hand2')
        self.var = variable
        self.from_ = float(from_)
        self.to = float(to)
        self.integer = integer
        self.accent = accent
        self.bind('<Configure>', lambda e: self._draw())
        self.bind('<Button-1>', self._set_from_x)
        self.bind('<B1-Motion>', self._set_from_x)
        self.var.trace_add('write', lambda *_: self._draw())

    def _value(self) -> float:
        try:
            v = float(self.var.get())
        except (TclError, ValueError, TypeError):
            v = self.from_
        return max(self.from_, min(self.to, v))

    def _set_from_x(self, event):
        w = max(32, self.winfo_width())
        pad = 10
        ratio = max(0.0, min(1.0, (event.x - pad) / max(1, w - 2 * pad)))
        val = self.from_ + ratio * (self.to - self.from_)
        self.var.set(int(round(val)) if self.integer else round(val))

    def _draw(self):
        self.delete('all')
        w = max(40, self.winfo_width() if self.winfo_width() > 1 else 160)
        h = max(20, self.winfo_height() if self.winfo_height() > 1 else 24)
        cy = h / 2
        pad = 10
        span = max(1, w - 2 * pad)
        ratio = (self._value() - self.from_) / max(1e-9, self.to - self.from_)
        knob_x = pad + ratio * span
        _round_rect(self, pad, cy - 3, w - pad, cy + 3, radius=3, fill='#1E293B', outline='')
        if knob_x > pad + 2:
            _round_rect(self, pad, cy - 3, knob_x, cy + 3, radius=3, fill=self.accent, outline='')
        self.create_oval(knob_x - 8, cy - 8, knob_x + 8, cy + 8, fill='#F8FAFC', outline=THEME['accent'], width=2)


class RoundedProgressBar(Canvas):
    """Slim rounded progress bar synced with a DoubleVar (0..100)."""
    def __init__(self, master, variable: DoubleVar, *, height=10, parent_bg=None):
        bg = parent_bg or master.cget('bg')
        super().__init__(master, height=height, bg=bg, highlightthickness=0, bd=0)
        self.var = variable
        self.bind('<Configure>', lambda e: self._draw())
        self.var.trace_add('write', lambda *_: self._draw())

    def _draw(self):
        self.delete('all')
        w = max(20, self.winfo_width() if self.winfo_width() > 1 else 300)
        h = max(8, self.winfo_height() if self.winfo_height() > 1 else 10)
        r = h / 2
        _round_rect(self, 0, 0, w, h, radius=r, fill='#1E293B', outline='')
        try:
            pct = max(0.0, min(100.0, float(self.var.get())))
        except (TclError, ValueError, TypeError):
            pct = 0.0
        if pct > 0:
            fill_w = max(h, w * pct / 100.0)
            color = THEME['success'] if pct >= 99.9 else THEME['cyan']
            _round_rect(self, 0, 0, fill_w, h, radius=r, fill=color, outline='')


class PipelineStepper(Canvas):
    """Visual 5-step indicator showing which stage of the video pipeline is active."""
    def __init__(self, master, *, parent_bg=None):
        bg = parent_bg or master.cget('bg')
        super().__init__(master, height=54, bg=bg, highlightthickness=0, bd=0)
        self._active = -1  # -1 idle, 0..4 active step, 5 all completed
        self._failed = False
        self.bind('<Configure>', lambda e: self._draw())

    def set_state(self, active_index: int, *, failed: bool = False):
        if self._active == active_index and self._failed == failed:
            return
        self._active = active_index
        self._failed = failed
        self._draw()

    def _draw(self):
        self.delete('all')
        w = max(320, self.winfo_width() if self.winfo_width() > 1 else 520)
        n = len(PIPELINE_STEPS)
        pad = 44
        step_w = (w - 2 * pad) / max(1, n - 1)
        cy = 18
        for i in range(n - 1):
            x1 = pad + i * step_w
            x2 = pad + (i + 1) * step_w
            done_line = self._active > i and not (self._failed and self._active == i)
            color = THEME['success'] if done_line else '#1F2937'
            self.create_line(x1 + 12, cy, x2 - 12, cy, fill=color, width=2)
        for i, label in enumerate(PIPELINE_STEPS):
            cx = pad + i * step_w
            if self._active >= n or i < self._active:
                fill, outline, text_c, sym, lbl_c = THEME['success'], THEME['success'], '#042F2E', '✓', THEME['text']
            elif i == self._active:
                if self._failed:
                    fill, outline, text_c, sym, lbl_c = THEME['danger'], THEME['danger'], '#FFFFFF', '!', '#FCA5A5'
                else:
                    fill, outline, text_c, sym, lbl_c = THEME['accent'], THEME['cyan'], '#FFFFFF', str(i + 1), THEME['cyan']
            else:
                fill, outline, text_c, sym, lbl_c = '#1E293B', '#334155', THEME['muted'], str(i + 1), THEME['dim']
            self.create_oval(cx - 11, cy - 11, cx + 11, cy + 11, fill=fill, outline=outline, width=1.5)
            self.create_text(cx, cy, text=sym, fill=text_c, font=(UI_FONT, 8, 'bold'))
            self.create_text(cx, 42, text=label, fill=lbl_c, font=(UI_FONT, 8, 'bold' if i == self._active else 'normal'))


def _step_index_from_status(text: str) -> int:
    lower = text.lower()
    if any(k in lower for k in ('xuất video', 'video_vi_')):
        return 4
    if any(k in lower for k in ('piper', 'edge neural', 'fpt.ai', 'viettel ai', 'lồng tiếng', 'chuẩn bị nhạc nền', 'tách nhạc nền nhanh', 'ghép âm thanh', 'render')):
        return 3
    if any(k in lower for k in ('marianmt', 'gemini', 'groq', 'openai', 'ollama', 'dịch', 'khung hình', 'phân tích', 'rà soát', 'xem & sửa phụ đề', 'translate')):
        return 2
    if any(k in lower for k in ('whisper', 'demucs', 'ffprobe', 'trích âm thanh', 'recognize')):
        return 1
    if 'yt-dlp' in lower or 'tải video' in lower:
        return 0
    return -1


@contextmanager
def connect_history(*, timeout=5.0):
    DATA.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(DATA / 'history.sqlite3', timeout=timeout)) as db, db:
        db.execute(
            'CREATE TABLE IF NOT EXISTS jobs('
            'id INTEGER PRIMARY KEY, created TEXT DEFAULT CURRENT_TIMESTAMP, source TEXT NOT NULL, '
            'status TEXT NOT NULL, output TEXT, detail TEXT)'
        )
        yield db


def record(source, status, output=None, detail=''):
    with connect_history() as db:
        db.execute('INSERT INTO jobs(source,status,output,detail) VALUES(?,?,?,?)', (source,status,str(output) if output else None,detail))


def run_batch(sources, opts, stop, emit, review_request=None):
    success = fail = 0

    def save_history(source, status, output=None, detail=''):
        try:
            record(source, status, output, detail)
        except (sqlite3.Error, OSError) as exc:
            emit(('log', f'Không lưu được lịch sử xử lý: {exc}'))

    try:
        for i, source in enumerate(sources):
            if stop.is_set():
                break
            emit(('log', f'--- Video {i + 1}/{len(sources)} ---'))
            pipe = None
            try:
                pipe = VideoJob(
                    Config(source=source, **opts),
                    lambda text: emit(('log', text)),
                    lambda percent: emit(('progress', (100 * i + percent) / len(sources))),
                    stop,
                    lambda text: emit(('status', f'Video {i + 1}/{len(sources)} · {text}')),
                )
                cb = (
                    (lambda dest, idx=i + 1, tot=len(sources): review_request(dest, idx, tot))
                    if (review_request is not None and opts.get('review_subtitles'))
                    else None
                )
                dest = pipe.run(review_callback=cb) if cb is not None else pipe.run()
            except Cancelled as exc:
                emit(('log', str(exc)))
                save_history(source, 'Đã dừng', pipe.dest if pipe else None, str(exc))
                break
            except Exception as exc:
                fail += 1
                emit(('log', f'Lỗi: {exc}'))
                if pipe and pipe.dest:
                    error_log = pipe.dest / 'error.log'
                    try:
                        error_log.write_text(traceback.format_exc(), encoding='utf-8')
                    except OSError as log_error:
                        emit(('log', f'Không ghi được chi tiết lỗi: {log_error}'))
                    else:
                        emit(('log', f'Chi tiết lỗi: {error_log}'))
                save_history(source, 'Lỗi', pipe.dest if pipe else None, str(exc))
            else:
                success += 1
                emit(('path', str(dest)))
                save_history(source, 'Hoàn tất', dest)
                emit(('progress', 100 * (i + 1) / len(sources)))
    except Exception as exc:
        emit(('log', f'Lỗi điều phối: {exc}'))
    finally:
        status = 'Đã dừng' if stop.is_set() else 'Kết thúc'
        emit(('done', f'{status}: {success} thành công, {fail} lỗi / {len(sources)} video.'))


def run_voice_preview(config, stop, emit):
    if config.tts_provider == 'piper':
        spec = select_voice(config.voice, config.speaker_id)
        name = spec.describe(config.speaker_id)
    else:
        _, voice_label = select_online_voice(config.tts_provider, config.tts_voice)
        name = f'{TTS_PROVIDER_LABELS.get(config.tts_provider, config.tts_provider)} · {voice_label}'
    try:
        job = VideoJob(config, lambda text: emit(('log', text)), lambda _: None,
                       stop, lambda text: emit(('preview_status', text)))
        job.preview_voice()
    except Cancelled:
        result = 'Đã dừng nghe thử.'
    except Exception as exc:
        emit(('log', f'Không nghe thử được {name}. {exc}'))
        result = 'Nghe thử thất bại. Xem nhật ký bên dưới.'
    else:
        result = f'Đã phát mẫu {name}.'
    emit(('done', result))


def open_path(path):
    if sys.platform == 'win32': os.startfile(str(path))
    else: subprocess.Popen(['open' if sys.platform=='darwin' else 'xdg-open', str(path)])


class UiEvents:
    """Keep the latest state and a bounded log preview even when Tk is busy."""
    def __init__(self):
        self.lock = threading.Lock()
        self.lines = deque(maxlen=128)
        self.values = {}

    def put(self, event):
        key, value = event
        with self.lock:
            if key == 'log':
                self.lines.append(str(value)[:8192])
            else:
                self.values[key] = value

    def drain(self):
        with self.lock:
            values, self.values = self.values, {}
            lines = list(self.lines)
            self.lines.clear()
        return values, lines


class App(Tk):
    def __init__(self):
        super().__init__()
        self.title(f'DoRa Studio {APP_VERSION} — AI Video Dubbing & Subtitles')
        self.geometry('1140x790')
        self.minsize(960, 700)
        self.configure(bg=THEME['bg'])
        _enable_windows_polish(self)

        self.events = UiEvents()
        self.stop = threading.Event()
        self.worker = None
        self._busy = False
        self.update_check_worker = None
        self._test_worker = None
        self.last = None
        self._placeholder_active = False

        saved = load_settings()
        self._provider_configs: dict[str, dict[str, str]] = {
            k: dict(v) for k, v in saved['providers'].items()
        }
        self._active_provider = saved['translator']
        cur_provider = self._provider_configs[self._active_provider]

        self._tts_provider_configs: dict[str, dict[str, str]] = {
            k: dict(v) for k, v in saved['tts_providers'].items()
        }
        self._active_tts_provider = saved['tts_provider']
        self._piper_voice = saved['voice']
        self._piper_speaker = saved['speaker_id']
        self._tts_pitch = saved['tts_pitch']
        self._vieneu_mode = normalize_vieneu_mode(saved.get('vieneu_mode', DEFAULT_VIENEU_MODE))
        self._vieneu_choices: list[tuple[str, str]] = get_vieneu_voice_choices()
        cur_tts = self._tts_provider_configs.get(self._active_tts_provider, {})

        self.output = StringVar(value=saved['output'])
        self.whisper = StringVar(value=saved['whisper'])
        self.music_mode = StringVar(value=saved['music_mode'])
        self.keep = BooleanVar(value=saved['music_mode'] != 'off')
        self.burn = BooleanVar(value=saved['burn'])
        self.export_clean = BooleanVar(value=saved['export_clean'])
        self.keep_resolution = BooleanVar(value=saved.get('keep_resolution', True))
        self.hw_encode = BooleanVar(value=saved.get('hw_encode', True))
        self.cookies = StringVar(value=saved['cookies'])
        self.music = DoubleVar(value=saved['music'])
        self.mask = IntVar(value=saved['mask'])

        self.translator = StringVar(value=self._active_provider)
        self.translator_style = StringVar(value=saved['translator_style'])
        self.translator_model = StringVar(value=cur_provider['model'])
        self.translator_base_url = StringVar(value=cur_provider['base_url'])
        self.translator_api_key = StringVar(value=cur_provider['api_key'])
        self.translator_context = StringVar(value=saved.get('translator_context', ''))
        self.translator_series = StringVar(value=saved.get('translator_series', ''))
        self.translator_vision = BooleanVar(value=saved.get('translator_vision', True))
        self.translator_proofread = BooleanVar(value=saved.get('translator_proofread', True))
        self.review_subtitles = BooleanVar(value=saved.get('review_subtitles', False))
        self._show_api_key = False
        self._pending_review = None
        self._review_win = None

        self.tts_provider = StringVar(value=self._active_tts_provider)
        self.tts_api_key = StringVar(value=cur_tts.get('api_key', ''))
        self._show_tts_api_key = False
        self._speaker_hdr_var = StringVar(value='Số')
        self._tts_key_label_var = StringVar(value='API Key')

        self.progress = DoubleVar(value=0)
        self.status = StringVar(value='Sẵn sàng — Dán link hoặc chọn video để bắt đầu')
        self._source_count_var = StringVar(value='0 nguồn')
        self._music_pct_var = StringVar(value='35%')
        self._mask_pct_var = StringVar(value='0% (tắt)')
        self._pct_label_var = StringVar(value='0%')
        self._translator_hint_var = StringVar(value='')
        self._whisper_pills: dict[str, ModernButton] = {}
        self._music_pills: dict[str, ModernButton] = {}
        self._provider_pills: dict[str, ModernButton] = {}
        self._style_pills: dict[str, ModernButton] = {}
        self._tts_pills: dict[str, ModernButton] = {}
        self._tab_pills: dict[str, ModernButton] = {}
        self._active_tab = 'dub'

        t2v_saved = load_t2v_settings()
        self._t2v_provider_configs: dict[str, dict[str, str]] = {
            k: dict(v) for k, v in t2v_saved['providers'].items()
        }
        self._t2v_active_provider = t2v_saved['provider']
        cur_t2v = self._t2v_provider_configs.get(self._t2v_active_provider, T2V_PROVIDER_DEFAULTS['gemini_omni'])
        self._t2v_scenes: list[SceneCard] = []
        self._t2v_card_widgets: list[dict] = []
        self._t2v_worker = None
        self._t2v_stop = threading.Event()
        self._t2v_busy = False
        self._t2v_queue: deque = deque()
        self._t2v_lock = threading.Lock()
        self._t2v_last_merged: Path | None = None
        self._t2v_last_dir: Path | None = None
        self._t2v_source_title = ''
        self._t2v_show_key = False
        self._t2v_provider_pills: dict[str, ModernButton] = {}

        self.t2v_source_url = StringVar(value='')
        self.t2v_scene_count = StringVar(value=t2v_saved['scene_count'])
        self.t2v_visual_style = StringVar(value=t2v_saved['visual_style'])
        self.t2v_provider = StringVar(value=self._t2v_active_provider)
        self.t2v_model = StringVar(value=cur_t2v.get('model', ''))
        self.t2v_api_key = StringVar(value=cur_t2v.get('api_key', ''))
        self.t2v_ratio = StringVar(value=t2v_saved['aspect_ratio'])
        self.t2v_duration = StringVar(value=f"{t2v_saved['duration']}s")
        self.t2v_resolution = StringVar(value=t2v_saved['resolution'])
        self.t2v_prefix = StringVar(value=t2v_saved['prefix'])
        self.t2v_output = StringVar(value=t2v_saved['output'])
        self.t2v_auto_merge = BooleanVar(value=bool(t2v_saved['auto_merge']))
        self.t2v_add_narration = BooleanVar(value=bool(t2v_saved['add_narration']))
        self.t2v_burn_sub = BooleanVar(value=bool(t2v_saved.get('burn_subtitles', True)))
        self.t2v_orig_vol = StringVar(value=f"{int(round(float(t2v_saved.get('orig_audio_vol', 0.25)) * 100))}%")
        self.t2v_progress = DoubleVar(value=0.0)
        self.t2v_status_var = StringVar(value='Sẵn sàng — Dán link YouTube → Copy prompt sang muse.ai → Nạp clip & Ghép MP4')
        self.t2v_pct_var = StringVar(value='0%')
        self._t2v_hint_var = StringVar(value='')

        self._configure_ttk_styles()
        self._build_layout()
        saved_speed = saved.get('voice_speed', 1.0)
        speed_idx = min(range(len(VOICE_SPEEDS)), key=lambda i: abs(VOICE_SPEEDS[i] - saved_speed))
        self.speed_menu.current(speed_idx)
        self._select_tts_provider(self._active_tts_provider, persist=False, initial=True)

        self.music.trace_add('write', lambda *_: self._sync_slider_labels())
        self.mask.trace_add('write', lambda *_: self._sync_slider_labels())
        self.progress.trace_add('write', lambda *_: self._sync_progress_label())
        self.t2v_progress.trace_add('write', lambda *_: self._sync_t2v_progress_label())
        self.whisper.trace_add('write', lambda *_: self._sync_whisper_pills())
        self._sync_whisper_pills()
        self._sync_music_pills()
        self._sync_slider_labels()
        self._sync_translator_ui()
        self._sync_t2v_provider_ui()
        self._switch_tab('dub')

        self.protocol('WM_DELETE_WINDOW', self.close)
        self.poll_timer = self.after(100, self.poll)
        self.update_timer = self.after(2000, lambda: self.check_updates(manual=False))
        active_label = TRANSLATOR_LABELS.get(self._active_provider, self._active_provider)
        tts_label = TTS_PROVIDER_LABELS.get(self._active_tts_provider, self._active_tts_provider)
        self.append(f'DoRa Studio v{APP_VERSION} sẵn sàng • Bộ dịch: {active_label} • Giọng: {tts_label} • Tự động lưu cục bộ.')

    def _configure_ttk_styles(self):
        self.option_add('*TCombobox*Listbox.background', THEME['input_bg'])
        self.option_add('*TCombobox*Listbox.foreground', THEME['text'])
        self.option_add('*TCombobox*Listbox.selectBackground', THEME['accent_soft'])
        self.option_add('*TCombobox*Listbox.selectForeground', THEME['cyan'])
        style = ttk.Style(self)
        style.theme_use('clam')
        style.configure(
            'Voice.TCombobox', padding=(6, 4), arrowcolor=THEME['cyan'],
            background=THEME['btn'], bordercolor=THEME['input_border'],
            lightcolor=THEME['input_border'], darkcolor=THEME['input_border'],
            fieldbackground=THEME['input_bg'], foreground=THEME['text'],
        )
        style.map(
            'Voice.TCombobox',
            fieldbackground=[('disabled', THEME['card_alt']), ('readonly', THEME['input_bg'])],
            foreground=[('disabled', THEME['dim']), ('readonly', THEME['text'])],
            background=[('active', THEME['btn_hover']), ('disabled', THEME['card_alt'])],
            bordercolor=[('focus', THEME['border_focus']), ('!focus', THEME['input_border'])],
            lightcolor=[('focus', THEME['border_focus']), ('!focus', THEME['input_border'])],
            darkcolor=[('focus', THEME['border_focus']), ('!focus', THEME['input_border'])],
            selectbackground=[('readonly', THEME['input_bg'])],
            selectforeground=[('readonly', THEME['text'])],
        )
        style.configure(
            'Dark.Vertical.TScrollbar',
            background='#1E293B', troughcolor=THEME['input_bg'],
            bordercolor=THEME['input_bg'], arrowcolor=THEME['muted'], relief='flat',
        )
        style.map('Dark.Vertical.TScrollbar', background=[('active', '#334155')])
        style.configure(
            'Dark.Treeview',
            background=THEME['input_bg'], fieldbackground=THEME['input_bg'],
            foreground=THEME['text'], bordercolor=THEME['border'],
            rowheight=28, font=(UI_FONT, 9),
        )
        style.configure(
            'Dark.Treeview.Heading',
            background=THEME['card_alt'], foreground=THEME['text'],
            bordercolor=THEME['border'], relief='flat', font=(UI_FONT, 9, 'bold'),
        )
        style.map('Dark.Treeview', background=[('selected', THEME['accent_soft'])], foreground=[('selected', THEME['cyan'])])

    def _card(self, parent, title: str, subtitle: str = '', right_builder=None, *, pady=12):
        outer = Frame(parent, bg=THEME['border'], padx=1, pady=1)
        inner = Frame(outer, bg=THEME['card'], padx=15, pady=pady)
        inner.pack(fill='both', expand=True)
        head = Frame(inner, bg=THEME['card'])
        head.pack(fill='x', pady=(0, 7))
        if right_builder:
            right = Frame(head, bg=THEME['card'])
            right.pack(side='right', anchor='ne', padx=(8, 0))
            right_builder(right)
        left = Frame(head, bg=THEME['card'])
        left.pack(side='left', fill='x', expand=True)
        Label(left, text=title, bg=THEME['card'], fg=THEME['text'], font=(UI_FONT, 11, 'bold')).pack(anchor='w')
        if subtitle:
            sub_lbl = Label(
                left, text=subtitle, bg=THEME['card'], fg=THEME['muted'],
                font=(UI_FONT, 8), anchor='w', justify='left', wraplength=320,
            )
            sub_lbl.pack(fill='x', pady=(1, 0))
            sub_lbl.bind('<Configure>', lambda e, lbl=sub_lbl: lbl.configure(wraplength=max(1, e.width - 4)))
        body = Frame(inner, bg=THEME['card'])
        body.pack(fill='both', expand=True)
        return outer, body

    def _styled_entry(self, parent, textvariable: StringVar, *, show: str = ''):
        wrap = Frame(parent, bg=THEME['input_border'], padx=1, pady=1)
        box = Frame(wrap, bg=THEME['input_bg'], padx=9, pady=4)
        box.pack(fill='both', expand=True)
        entry = Entry(
            box, textvariable=textvariable, bg=THEME['input_bg'], fg=THEME['text'],
            insertbackground=THEME['cyan'], relief='flat', bd=0, font=(UI_FONT, 9),
            highlightthickness=0, show=show,
        )
        entry.pack(fill='x', expand=True)
        entry.bind('<FocusIn>', lambda e: wrap.configure(bg=THEME['border_focus']))
        entry.bind('<FocusOut>', lambda e: (wrap.configure(bg=THEME['input_border']), self._persist_settings()))
        return wrap, entry

    def _toggle_row(self, parent, title: str, subtitle: str, variable: BooleanVar, active_color=THEME['success']):
        row = Frame(parent, bg=THEME['card'])
        row.pack(fill='x', pady=3)
        switch = ToggleSwitch(row, variable, active_color=active_color, parent_bg=THEME['card'])
        switch.pack(side='right', padx=(10, 0))
        txt = Frame(row, bg=THEME['card'], cursor='hand2')
        txt.pack(side='left', fill='x', expand=True)
        lbl1 = Label(txt, text=title, bg=THEME['card'], fg=THEME['text'], font=(UI_FONT, 9, 'bold'), cursor='hand2')
        lbl1.pack(anchor='w')
        lbl2 = Label(txt, text=subtitle, bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8), cursor='hand2')
        lbl2.pack(anchor='w')
        for widget in (txt, lbl1, lbl2):
            widget.bind('<Button-1>', lambda e, sw=switch: sw.toggle())
        return row

    def _settings_panel(self, parent):
        # Keep Start / Stop outside the scroll area, including at 960 x 700.
        parent.rowconfigure(0, weight=1)
        area = Frame(parent, bg=THEME['bg'])
        area.grid(row=0, column=0, sticky='nsew', pady=(0, 8))
        self.settings_canvas = canvas = Canvas(area, width=1, height=1, bg=THEME['bg'],
                                               bd=0, highlightthickness=0)
        bar = ttk.Scrollbar(area, orient='vertical', command=canvas.yview, style='Dark.Vertical.TScrollbar')
        canvas.configure(yscrollcommand=bar.set, yscrollincrement=16)
        canvas.pack(side='left', fill='both', expand=True)
        panel = Frame(canvas, bg=THEME['bg'])
        panel.columnconfigure(0, weight=1)
        entry = canvas.create_window(0, 0, anchor='nw', window=panel)

        def sync_scroll(_=None):
            canvas.configure(scrollregion=canvas.bbox('all'))
            need_bar = panel.winfo_reqheight() > max(1, canvas.winfo_height()) + 2
            if need_bar and not bar.winfo_ismapped():
                bar.pack(side='right', fill='y', padx=(4, 0))
            elif not need_bar and bar.winfo_ismapped():
                bar.pack_forget()
                canvas.yview_moveto(0.0)

        def on_canvas_configure(event):
            canvas.itemconfigure(entry, width=event.width)
            sync_scroll()

        canvas.bind('<Configure>', on_canvas_configure)
        panel.bind('<Configure>', sync_scroll)

        def scroll(event):
            if event.widget not in (canvas, panel) and not str(event.widget).startswith(str(panel) + '.'):
                return
            if canvas.yview() != (0.0, 1.0):
                canvas.yview_scroll(-2 if event.delta > 0 else 2, 'units')

        self.bind('<MouseWheel>', scroll, add='+')
        return panel

    def _voice_controls(self, parent):
        tts_row = Frame(parent, bg=THEME['card'])
        tts_row.pack(fill='x', pady=(0, 5))
        for idx, prov_key in enumerate(TTS_PROVIDERS):
            tts_row.columnconfigure(idx, weight=1)
            btn = ModernButton(
                tts_row, text=TTS_PROVIDER_LABELS[prov_key],
                command=lambda k=prov_key: self._select_tts_provider(k),
                width=50, height=24, radius=6, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 3, 0))
            self._tts_pills[prov_key] = btn

        row = Frame(parent, bg=THEME['card'])
        row.pack(fill='x', pady=(0, 3))
        row.columnconfigure(0, weight=1)
        Label(row, text='Giọng đọc', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).grid(
            row=0, column=0, sticky='w', padx=(0, 4), pady=(0, 3))
        Label(row, textvariable=self._speaker_hdr_var, bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).grid(
            row=0, column=1, sticky='w', padx=(0, 4), pady=(0, 3))
        Label(row, text='Tốc độ', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).grid(
            row=0, column=2, sticky='w', padx=(0, 4), pady=(0, 3))

        self.voice_menu = ttk.Combobox(row, values=[v.label for v in VOICES], state='readonly',
                                       width=7, font=(UI_FONT, 9), style='Voice.TCombobox')
        self.voice_menu.grid(row=1, column=0, sticky='ew', padx=(0, 4))
        self.speaker_menu = ttk.Combobox(row, width=7, height=12, state='readonly',
                                         font=(UI_FONT, 9), style='Voice.TCombobox')
        self.speaker_menu.grid(row=1, column=1, sticky='ew', padx=(0, 4))
        self.speed_menu = ttk.Combobox(row, values=[f'{s:g}x' for s in VOICE_SPEEDS], width=4, state='readonly',
                                       font=(UI_FONT, 9), style='Voice.TCombobox')
        self.speed_menu.grid(row=1, column=2, sticky='ew', padx=(0, 4))

        def scroll_settings(event):
            # Scrolling the panel must not silently change a selected speaker or speed.
            if self.settings_canvas.yview() != (0.0, 1.0):
                self.settings_canvas.yview_scroll(-2 if event.delta > 0 else 2, 'units')
            return 'break'

        for menu in (self.voice_menu, self.speaker_menu, self.speed_menu):
            menu.bind('<MouseWheel>', scroll_settings)
        self.listen_btn = ModernButton(
            row, text='▶ Nghe thử', command=lambda: self.start(preview=True),
            width=78, height=27, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'], border_color='#1E3A8A',
        )
        self.listen_btn.grid(row=1, column=3, sticky='ns')

        self._tts_apikey_row = Frame(parent, bg=THEME['card'])
        Label(self._tts_apikey_row, textvariable=self._tts_key_label_var, bg=THEME['card'], fg=THEME['muted'],
              font=(UI_FONT, 8)).pack(side='left', padx=(0, 6))
        tts_key_wrap, self._tts_apikey_entry = self._styled_entry(self._tts_apikey_row, self.tts_api_key, show='•')
        tts_key_wrap.pack(side='left', fill='x', expand=True)
        self._tts_eye_btn = ModernButton(
            self._tts_apikey_row, text='Hiện', command=self._toggle_tts_api_key_visibility,
            width=48, height=26, radius=7, font=(UI_FONT, 8), parent_bg=THEME['card'],
        )
        self._tts_eye_btn.pack(side='right', padx=(6, 0))

        self._clone_voice_row = Frame(parent, bg=THEME['card'])
        self._clone_voice_row.columnconfigure(0, weight=2)
        self._clone_voice_row.columnconfigure(1, weight=2)
        self._clone_voice_row.columnconfigure(2, weight=1)
        self._import_clone_btn = ModernButton(
            self._clone_voice_row, text='📂 Nạp thu âm (5–10s)', command=self._import_custom_voice,
            width=118, height=26, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'], border_color=THEME['cyan'],
        )
        self._import_clone_btn.grid(row=0, column=0, sticky='ew', padx=(0, 4))
        self._rec_clone_btn = ModernButton(
            self._clone_voice_row, text='🎙 Thu mic', command=self._record_custom_voice_dialog,
            width=82, height=26, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['success_soft'], hover_color='#065F46', fg_color='#6EE7B7', border_color='#047857',
        )
        self._rec_clone_btn.grid(row=0, column=1, sticky='ew', padx=(0, 4))
        self._del_clone_btn = ModernButton(
            self._clone_voice_row, text='× Xóa', command=self._delete_selected_custom_voice,
            width=52, height=26, radius=7, font=(UI_FONT, 8), parent_bg=THEME['card'],
        )
        self._del_clone_btn.grid(row=0, column=2, sticky='ew')

        self.voice_note = Label(parent, bg=THEME['card'], fg=THEME['dim'], font=(UI_FONT, 8),
                                anchor='w', justify='left', wraplength=270)
        self.voice_note.pack(fill='x', pady=(0, 6))
        self.voice_note.bind('<Configure>', lambda e: self.voice_note.configure(wraplength=max(1, e.width - 4)))
        self.voice_menu.bind('<<ComboboxSelected>>', self._voice_changed)
        self.speaker_menu.bind('<<ComboboxSelected>>', self._speaker_or_pitch_changed)
        self.speed_menu.bind('<<ComboboxSelected>>', lambda e: self._persist_settings())

    def _build_layout(self):
        # Top Header Bar
        header = Frame(self, bg=THEME['header'], padx=16, pady=10)
        header.pack(fill='x')
        Frame(self, bg=THEME['border'], height=1).pack(fill='x')

        brand = Frame(header, bg=THEME['header'])
        brand.pack(side='left')
        logo = Canvas(brand, width=38, height=38, bg=THEME['header'], highlightthickness=0, bd=0)
        logo.pack(side='left', padx=(0, 10))
        _round_rect(logo, 2, 2, 36, 36, radius=10, fill=THEME['accent'], outline=THEME['cyan'], width=1.5)
        logo.create_polygon(15, 11, 15, 27, 27, 19, fill='#FFFFFF', outline='')

        title_col = Frame(brand, bg=THEME['header'])
        title_col.pack(side='left')
        top_row = Frame(title_col, bg=THEME['header'])
        top_row.pack(anchor='w')
        Label(top_row, text='DoRa Studio', bg=THEME['header'], fg=THEME['text'], font=(UI_FONT, 15, 'bold')).pack(side='left')
        badge = Frame(top_row, bg=THEME['accent_soft'], padx=7, pady=2)
        badge.pack(side='left', padx=(8, 0), pady=(2, 0))
        Label(badge, text=f'v{APP_VERSION}', bg=THEME['accent_soft'], fg=THEME['cyan'], font=(UI_FONT, 8, 'bold')).pack()
        Label(
            title_col,
            text='AI Dubbing • Text-to-Video',
            bg=THEME['header'], fg=THEME['muted'], font=(UI_FONT, 8),
        ).pack(anchor='w', pady=(1, 0))

        # 2-Tab Segmented Switcher in Header (zero extra vertical height)
        tab_outer = Frame(header, bg=THEME['border'], padx=1, pady=1)
        tab_outer.pack(side='left', padx=(16, 8))
        tab_track = Frame(tab_outer, bg=THEME['input_bg'], padx=3, pady=3)
        tab_track.pack()
        for t_idx, (t_key, t_label, t_w) in enumerate((
            ('dub', '🎙 Dịch & Lồng tiếng', 146),
            ('t2v', '🎬 Text → Video AI', 142),
        )):
            btn = ModernButton(
                tab_track, text=t_label, command=lambda k=t_key: self._switch_tab(k),
                width=t_w, height=30, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['input_bg'],
            )
            btn.pack(side='left', padx=(0 if t_idx == 0 else 4, 0))
            self._tab_pills[t_key] = btn

        toolbar = Frame(header, bg=THEME['header'])
        toolbar.pack(side='right')
        self.updatebtn = ModernButton(
            toolbar, text='↻ Cập nhật', command=lambda: self.check_updates(manual=True),
            width=108, height=34, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['header'],
            border_color=THEME['input_border'],
        )
        self.updatebtn.pack(side='right', padx=(5, 0))
        ModernButton(
            toolbar, text='Lịch sử', command=self.history,
            width=68, height=34, font=(UI_FONT, 8), parent_bg=THEME['header'],
            border_color=THEME['input_border'],
        ).pack(side='right', padx=(5, 0))
        ModernButton(
            toolbar, text='Thư mục', command=self.open_output,
            width=80, height=34, font=(UI_FONT, 8), parent_bg=THEME['header'],
            border_color=THEME['input_border'],
        ).pack(side='right', padx=(5, 0))
        ModernButton(
            toolbar, text='▶ Xem video', command=self.preview,
            width=96, height=34, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['header'],
            bg_color='#132238', hover_color='#1E3A5F', fg_color=THEME['cyan'], border_color='#1E3A5F',
        ).pack(side='right')

        # Shared Tab Container
        self._tab_container = Frame(self, bg=THEME['bg'])
        self._tab_container.pack(fill='both', expand=True)

        # Tab 1: Dubbing & Subtitles (Main 2-Column Workspace)
        self._dub_frame = content = Frame(self._tab_container, bg=THEME['bg'], padx=16, pady=12)
        content.pack(fill='both', expand=True)
        content.columnconfigure(0, weight=3, uniform='col')
        content.columnconfigure(1, weight=2, uniform='col')
        content.rowconfigure(0, weight=1)

        left_col = Frame(content, bg=THEME['bg'])
        left_col.grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        left_col.columnconfigure(0, weight=1)
        left_col.rowconfigure(2, weight=1)

        right_col = Frame(content, bg=THEME['bg'])
        right_col.grid(row=0, column=1, sticky='nsew', padx=(8, 0))
        right_col.columnconfigure(0, weight=1)

        # Left Card 1: Sources
        def _source_actions(bar):
            ModernButton(
                bar, text='Dán link', command=self.paste_clipboard,
                width=76, height=27, radius=7, font=(UI_FONT, 9), parent_bg=THEME['card'],
            ).pack(side='left', padx=(0, 5))
            ModernButton(
                bar, text='+ Thêm file', command=self.pick,
                width=92, height=27, radius=7, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['card'],
                bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'],
            ).pack(side='left', padx=(0, 5))
            ModernButton(
                bar, text='Xóa', command=self.clear_sources,
                width=48, height=27, radius=7, font=(UI_FONT, 9), parent_bg=THEME['card'],
            ).pack(side='left')

        src_card, src_body = self._card(
            left_col,
            'Nguồn Video',
            'Dán link YouTube, Douyin, TikTok... hoặc chọn file máy',
            right_builder=_source_actions,
            pady=10,
        )
        src_card.grid(row=0, column=0, sticky='ew', pady=(0, 10))

        src_wrap = Frame(src_body, bg=THEME['input_border'], padx=1, pady=1)
        src_wrap.pack(fill='x')
        src_inner = Frame(src_wrap, bg=THEME['input_bg'], padx=8, pady=5)
        src_inner.pack(fill='both', expand=True)
        self.sources = Text(
            src_inner, height=3, wrap='none', font=(UI_FONT, 9),
            bg=THEME['input_bg'], fg=THEME['text'], insertbackground=THEME['cyan'],
            relief='flat', bd=0, highlightthickness=0,
        )
        src_scroll = ttk.Scrollbar(src_inner, command=self.sources.yview, style='Dark.Vertical.TScrollbar')
        self.sources.configure(yscrollcommand=src_scroll.set)
        src_scroll.pack(side='right', fill='y')
        self.sources.pack(side='left', fill='both', expand=True)
        self.sources.bind('<FocusIn>', lambda e: (src_wrap.configure(bg=THEME['border_focus']), self._clear_placeholder()))
        self.sources.bind('<FocusOut>', lambda e: (src_wrap.configure(bg=THEME['input_border']), self._restore_placeholder()))
        self.sources.bind('<KeyRelease>', lambda e: self._update_source_count())
        self._restore_placeholder()

        src_meta = Frame(src_body, bg=THEME['card'])
        src_meta.pack(fill='x', pady=(5, 0))
        Label(src_meta, textvariable=self._source_count_var, bg=THEME['card'], fg=THEME['cyan'], font=(UI_FONT, 8, 'bold')).pack(side='left')
        Label(src_meta, text='Tự động tách URL sạch khi dán đoạn text chia sẻ', bg=THEME['card'], fg=THEME['dim'], font=(UI_FONT, 8)).pack(side='right')

        # Left Card 2: AI Translator & Context Settings
        def _translator_actions(bar):
            self.testapibtn = ModernButton(
                bar, text='✓ Test kết nối', command=self.test_translator,
                width=108, height=27, radius=7, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['card'],
                bg_color=THEME['success_soft'], hover_color='#065F46', fg_color='#6EE7B7', border_color='#047857',
            )
            self.testapibtn.pack(side='right')

        tr_card, tr_body = self._card(
            left_col,
            'Bộ dịch AI & Ngữ cảnh',
            'Dịch theo mạch truyện, giữ tên riêng/xưng hô & căn nhịp thoại',
            right_builder=_translator_actions,
            pady=10,
        )
        tr_card.grid(row=1, column=0, sticky='ew', pady=(0, 10))

        prov_row = Frame(tr_body, bg=THEME['card'])
        prov_row.pack(fill='x', pady=(0, 7))
        for idx, prov_key in enumerate(TRANSLATOR_PROVIDERS):
            prov_row.columnconfigure(idx, weight=1)
            btn = ModernButton(
                prov_row, text=TRANSLATOR_LABELS[prov_key],
                command=lambda k=prov_key: self._select_provider(k),
                width=120, height=30, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 5, 0))
            self._provider_pills[prov_key] = btn

        style_row = Frame(tr_body, bg=THEME['card'])
        style_row.pack(fill='x', pady=(0, 7))
        Label(style_row, text='Phong cách:', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 6))
        style_pills_wrap = Frame(style_row, bg=THEME['card'])
        style_pills_wrap.pack(side='left', fill='x', expand=True)
        for idx, (s_key, (s_label, _)) in enumerate(TRANSLATION_STYLES.items()):
            style_pills_wrap.columnconfigure(idx, weight=1)
            btn = ModernButton(
                style_pills_wrap, text=s_label,
                command=lambda k=s_key: self._select_style(k),
                width=94, height=26, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 4, 0))
            self._style_pills[s_key] = btn

        self._trans_fields_frame = Frame(tr_body, bg=THEME['card'])
        self._trans_fields_frame.pack(fill='x')

        self._model_url_row = Frame(self._trans_fields_frame, bg=THEME['card'])
        self._model_url_row.pack(fill='x', pady=(0, 6))

        self._model_box = Frame(self._model_url_row, bg=THEME['card'])
        self._model_box.pack(side='left', fill='x', expand=True)
        Label(self._model_box, text='Model', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 6))
        model_wrap, _ = self._styled_entry(self._model_box, self.translator_model)
        model_wrap.pack(side='left', fill='x', expand=True)

        self._url_box = Frame(self._model_url_row, bg=THEME['card'])
        Label(self._url_box, text='URL', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(10, 6))
        url_wrap, _ = self._styled_entry(self._url_box, self.translator_base_url)
        url_wrap.pack(side='left', fill='x', expand=True)

        self._apikey_row = Frame(self._trans_fields_frame, bg=THEME['card'])
        Label(self._apikey_row, text='API Key', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 6))
        key_wrap, self._apikey_entry = self._styled_entry(self._apikey_row, self.translator_api_key, show='•')
        key_wrap.pack(side='left', fill='x', expand=True)
        self._eye_btn = ModernButton(
            self._apikey_row, text='Hiện', command=self._toggle_api_key_visibility,
            width=54, height=28, radius=7, font=(UI_FONT, 8), parent_bg=THEME['card'],
        )
        self._eye_btn.pack(side='right', padx=(6, 0))

        self._context_row = Frame(self._trans_fields_frame, bg=THEME['card'])
        Label(self._context_row, text='Bộ phim', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 5))
        self.series_combo = ttk.Combobox(
            self._context_row, textvariable=self.translator_series,
            values=list_series_names(), width=14, font=(UI_FONT, 8), style='Voice.TCombobox',
        )
        self.series_combo.pack(side='left')
        self.series_combo.bind('<<ComboboxSelected>>', lambda e: self._persist_settings())
        self._series_del_btn = ModernButton(
            self._context_row, text='×', command=self._clear_or_delete_series,
            width=24, height=26, radius=6, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['card'],
        )
        self._series_del_btn.pack(side='left', padx=(4, 8))
        Label(self._context_row, text='Ghi chú', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 5))
        ctx_wrap, self._context_entry = self._styled_entry(self._context_row, self.translator_context)
        ctx_wrap.pack(side='left', fill='x', expand=True)

        self._translator_hint_label = Label(
            tr_body, textvariable=self._translator_hint_var,
            bg=THEME['card'], fg=THEME['dim'], font=(UI_FONT, 8), anchor='w', justify='left', wraplength=420,
        )
        self._translator_hint_label.pack(fill='x', pady=(5, 0))
        self._translator_hint_label.bind(
            '<Configure>',
            lambda e: self._translator_hint_label.configure(wraplength=max(1, e.width - 4)),
        )

        # Left Card 3: Progress & Console
        prog_card, prog_body = self._card(left_col, 'Tiến trình & Nhật ký', pady=10)
        prog_card.grid(row=2, column=0, sticky='nsew')

        self.stepper = PipelineStepper(prog_body, parent_bg=THEME['card'])
        self.stepper.pack(fill='x', pady=(0, 8))

        bar_top = Frame(prog_body, bg=THEME['card'])
        bar_top.pack(fill='x', pady=(0, 5))
        Label(bar_top, textvariable=self.status, bg=THEME['card'], fg=THEME['text'], font=(UI_FONT, 9, 'bold')).pack(side='left')
        Label(bar_top, textvariable=self._pct_label_var, bg=THEME['card'], fg=THEME['cyan'], font=(UI_FONT, 10, 'bold')).pack(side='right')

        self.progressbar = RoundedProgressBar(prog_body, self.progress, height=10, parent_bg=THEME['card'])
        self.progressbar.pack(fill='x', pady=(0, 8))

        log_wrap = Frame(prog_body, bg=THEME['border'], padx=1, pady=1)
        log_wrap.pack(fill='both', expand=True)
        log_inner = Frame(log_wrap, bg=THEME['input_bg'])
        log_inner.pack(fill='both', expand=True)
        self.log = Text(
            log_inner, height=5, wrap='word', font=(MONO_FONT, 9),
            bg=THEME['input_bg'], fg='#CBD5E1', state='disabled',
            relief='flat', bd=0, padx=10, pady=6, highlightthickness=0,
        )
        self.log.tag_configure('info', foreground='#CBD5E1')
        self.log.tag_configure('video', foreground=THEME['cyan'], font=(MONO_FONT, 9, 'bold'))
        self.log.tag_configure('ok', foreground='#6EE7B7')
        self.log.tag_configure('warn', foreground='#FCD34D')
        self.log.tag_configure('err', foreground='#FCA5A5')
        log_bar = ttk.Scrollbar(log_inner, command=self.log.yview, style='Dark.Vertical.TScrollbar')
        self.log.configure(yscrollcommand=log_bar.set)
        log_bar.pack(side='right', fill='y')
        self.log.pack(side='left', fill='both', expand=True)

        settings = self._settings_panel(right_col)
        # Right Card 1: Paths & Cookies
        path_card, path_body = self._card(settings, 'Lưu trữ & Tải Link', pady=9)
        path_card.grid(row=0, column=0, sticky='ew', pady=(0, 8))

        Label(path_body, text='Thư mục lưu kết quả', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(anchor='w', pady=(0, 3))
        out_row = Frame(path_body, bg=THEME['card'])
        out_row.pack(fill='x', pady=(0, 6))
        out_wrap, _ = self._styled_entry(out_row, self.output)
        out_wrap.pack(side='left', fill='x', expand=True)
        ModernButton(
            out_row, text='Chọn', command=self.pick_out,
            width=64, height=29, radius=7, font=(UI_FONT, 9), parent_bg=THEME['card'],
        ).pack(side='right', padx=(8, 0))

        Label(path_body, text='Cookies yt-dlp (tùy chọn, nếu cần đăng nhập)', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(anchor='w', pady=(0, 3))
        ck_row = Frame(path_body, bg=THEME['card'])
        ck_row.pack(fill='x')
        ck_wrap, _ = self._styled_entry(ck_row, self.cookies)
        ck_wrap.pack(side='left', fill='x', expand=True)
        ModernButton(
            ck_row, text='Chọn', command=self.pick_cookies,
            width=64, height=29, radius=7, font=(UI_FONT, 9), parent_bg=THEME['card'],
        ).pack(side='right', padx=(8, 0))

        # Right Card 2: AI & Export Settings
        cfg_card, cfg_body = self._card(settings, 'Giọng đọc, Nhận diện & Xuất Video', pady=9)
        cfg_card.grid(row=1, column=0, sticky='ew', pady=(0, 4))

        self._voice_controls(cfg_body)
        Label(cfg_body, text='Mô hình nhận diện giọng nói (Whisper CPU)', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(anchor='w', pady=(0, 4))
        pill_row = Frame(cfg_body, bg=THEME['card'])
        pill_row.pack(fill='x', pady=(0, 6))
        for idx, (val, caption) in enumerate((('tiny', 'Nhanh'), ('base', 'Cân bằng'), ('small', 'Chuẩn'), ('medium', 'Cao'))):
            pill_row.columnconfigure(idx, weight=1)
            btn = ModernButton(
                pill_row, text=f'{caption}\n{val}', command=lambda v=val: self.whisper.set(v),
                width=64, height=34, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 4, 0))
            self._whisper_pills[val] = btn

        Label(cfg_body, text='Nhạc nền gốc', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(anchor='w', pady=(0, 3))
        music_pill_row = Frame(cfg_body, bg=THEME['card'])
        music_pill_row.pack(fill='x', pady=(0, 4))
        for idx, m_key in enumerate(MUSIC_MODES):
            music_pill_row.columnconfigure(idx, weight=1)
            btn = ModernButton(
                music_pill_row, text=MUSIC_MODE_LABELS[m_key],
                command=lambda k=m_key: self._select_music_mode(k),
                width=72, height=26, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 4, 0))
            self._music_pills[m_key] = btn

        music_head = Frame(cfg_body, bg=THEME['card'])
        music_head.pack(fill='x', pady=(2, 0))
        Label(music_head, text='Âm lượng nhạc nền', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left')
        Label(music_head, textvariable=self._music_pct_var, bg=THEME['card'], fg=THEME['cyan'], font=(UI_FONT, 9, 'bold')).pack(side='right')
        ModernSlider(cfg_body, self.music, from_=0, to=100, integer=False, height=18, parent_bg=THEME['card']).pack(fill='x', pady=(1, 3))

        self._toggle_row(cfg_body, 'Cho AI xem hình ảnh video', 'Gemini nhìn nhân vật & chữ Trung in trên hình', self.translator_vision, active_color=THEME['cyan'])
        self._toggle_row(cfg_body, 'Tự rà soát & chuẩn hóa bản dịch', 'Đọc lại toàn bài để chỉnh xưng hô & câu sượng', self.translator_proofread, active_color=THEME['success'])
        self._toggle_row(cfg_body, 'Xem & sửa phụ đề trước khi lồng tiếng', 'Tạm dừng mở bảng song ngữ trước khi xuất video', self.review_subtitles, active_color=THEME['warning'])
        self._toggle_row(cfg_body, 'Gắn phụ đề tiếng Việt cứng', 'Tự căn cỡ chữ chuẩn cho khung dọc & ngang', self.burn, active_color=THEME['accent'])
        self._toggle_row(cfg_body, 'Giữ độ phân giải gốc (tối đa 1080p)', 'Không ép phóng to video 720p · Tự dùng GPU nếu có', self.keep_resolution, active_color=THEME['success'])
        self._toggle_row(cfg_body, 'Xuất thêm bản sạch (không phụ đề)', 'Tắt đi để render nhanh gấp đôi và tiết kiệm đĩa', self.export_clean, active_color=THEME['accent'])

        mask_head = Frame(cfg_body, bg=THEME['card'])
        mask_head.pack(fill='x', pady=(2, 0))
        Label(mask_head, text='Che dải đen phụ đề gốc phía dưới', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left')
        Label(mask_head, textvariable=self._mask_pct_var, bg=THEME['card'], fg=THEME['cyan'], font=(UI_FONT, 9, 'bold')).pack(side='right')
        ModernSlider(cfg_body, self.mask, from_=0, to=40, integer=True, height=18, accent=THEME['warning'], parent_bg=THEME['card']).pack(fill='x', pady=(1, 0))

        # Right Action Buttons
        cta = Frame(right_col, bg=THEME['bg'])
        cta.grid(row=1, column=0, sticky='ew')
        cta.columnconfigure(0, weight=3)
        cta.columnconfigure(1, weight=1)
        self.startbtn = ModernButton(
            cta, text='▶   Bắt đầu xử lý', command=self.start,
            bg_color=THEME['accent'], hover_color=THEME['accent_hover'], fg_color='#FFFFFF',
            font=(UI_FONT, 11, 'bold'), height=46, radius=10, parent_bg=THEME['bg'],
        )
        self.startbtn.grid(row=0, column=0, sticky='ew', padx=(0, 8))
        self.stopbtn = ModernButton(
            cta, text='■  Dừng', command=self.cancel, state='disabled',
            bg_color=THEME['danger'], hover_color=THEME['danger_hover'], fg_color='#FFFFFF',
            font=(UI_FONT, 10, 'bold'), width=96, height=46, radius=10, parent_bg=THEME['bg'],
        )
        self.stopbtn.grid(row=0, column=1, sticky='ew')

        # Tab 2: Text-to-Video Storyboard Studio
        self._t2v_frame = Frame(self._tab_container, bg=THEME['bg'], padx=16, pady=10)
        self._build_t2v_tab(self._t2v_frame)

        # Footer note
        footer = Frame(self, bg=THEME['bg'], padx=18, pady=5)
        footer.pack(fill='x')
        Label(
            footer,
            text='Cấu hình & API key được lưu cục bộ trên máy tại %LOCALAPPDATA%\\DoRaStudio\\. Chỉ xử lý nội dung có quyền sử dụng.',
            bg=THEME['bg'], fg=THEME['dim'], font=(UI_FONT, 8),
        ).pack(side='left')

    def _stash_current_provider(self):
        prov = getattr(self, '_active_provider', None)
        configs = getattr(self, '_provider_configs', None)
        if not isinstance(prov, str) or not isinstance(configs, dict) or prov not in configs:
            return
        configs[prov] = {
            'model': self.translator_model.get().strip(),
            'base_url': self.translator_base_url.get().strip(),
            'api_key': self.translator_api_key.get().strip(),
        }

    def _stash_current_tts(self):
        prov = getattr(self, '_active_tts_provider', None)
        tts_cfgs = getattr(self, '_tts_provider_configs', None)
        if not isinstance(prov, str) or not isinstance(tts_cfgs, dict):
            return
        if prov == 'piper':
            idx = self.voice_menu.current() if hasattr(self, 'voice_menu') else -1
            if 0 <= idx < len(VOICES):
                self._piper_voice = VOICES[idx].key
                spk = self.speaker_menu.current() if hasattr(self, 'speaker_menu') else 0
                if 0 <= spk < VOICES[idx].speakers:
                    self._piper_speaker = spk
            return
        voices = getattr(self, '_vieneu_choices', None) if prov == 'vieneu' else TTS_VOICES_BY_PROVIDER.get(prov)
        if not voices:
            return
        entry = dict(tts_cfgs.get(prov, TTS_PROVIDER_DEFAULTS[prov]))
        idx = self.voice_menu.current() if hasattr(self, 'voice_menu') else -1
        if 0 <= idx < len(voices):
            entry['voice'] = voices[idx][0]
        if prov in ('fpt', 'viettel') and hasattr(self, 'tts_api_key'):
            entry['api_key'] = self.tts_api_key.get().strip()
        tts_cfgs[prov] = entry
        if prov == 'edge' and hasattr(self, 'speaker_menu'):
            p_idx = self.speaker_menu.current()
            if 0 <= p_idx < len(VOICE_PITCHES):
                self._tts_pitch = VOICE_PITCHES[p_idx]
        elif prov == 'vieneu' and hasattr(self, 'speaker_menu'):
            m_idx = self.speaker_menu.current()
            if 0 <= m_idx < len(VIENEU_MODES):
                self._vieneu_mode = VIENEU_MODES[m_idx][0]

    def _persist_settings(self):
        configs = getattr(self, '_provider_configs', None)
        if not isinstance(configs, dict):
            return
        try:
            self._stash_current_provider()
            self._stash_current_tts()
            tts_cfgs = getattr(self, '_tts_provider_configs', {})
            speed_idx = self.speed_menu.current() if hasattr(self, 'speed_menu') else -1
            speed = VOICE_SPEEDS[speed_idx] if 0 <= speed_idx < len(VOICE_SPEEDS) else 1.0
            save_settings({
                'output': self.output.get().strip(),
                'whisper': self.whisper.get(),
                'voice': getattr(self, '_piper_voice', VOICES[0].key),
                'speaker_id': getattr(self, '_piper_speaker', 0),
                'voice_speed': normalize_voice_speed(speed),
                'tts_provider': getattr(self, '_active_tts_provider', 'piper'),
                'tts_pitch': normalize_voice_pitch(getattr(self, '_tts_pitch', DEFAULT_VOICE_PITCH)),
                'vieneu_mode': normalize_vieneu_mode(getattr(self, '_vieneu_mode', DEFAULT_VIENEU_MODE)),
                'tts_providers': {k: dict(v) for k, v in tts_cfgs.items()},
                'keep': bool(self.keep.get()),
                'music_mode': self.music_mode.get(),
                'burn': bool(self.burn.get()),
                'export_clean': bool(self.export_clean.get()),
                'keep_resolution': bool(self.keep_resolution.get()),
                'hw_encode': bool(self.hw_encode.get()),
                'cookies': self.cookies.get().strip(),
                'music': float(self.music.get()),
                'mask': int(self.mask.get()),
                'translator': self._active_provider,
                'translator_style': self.translator_style.get(),
                'translator_context': self.translator_context.get().strip() if hasattr(self, 'translator_context') else '',
                'translator_series': self.translator_series.get().strip() if hasattr(self, 'translator_series') else '',
                'translator_vision': bool(self.translator_vision.get()) if hasattr(self, 'translator_vision') else True,
                'translator_proofread': bool(self.translator_proofread.get()) if hasattr(self, 'translator_proofread') else True,
                'review_subtitles': bool(self.review_subtitles.get()) if hasattr(self, 'review_subtitles') else False,
                'providers': {k: dict(v) for k, v in configs.items()},
            })
            if isinstance(getattr(self, '_t2v_provider_configs', None), dict):
                self._t2v_persist_settings()
        except (OSError, TclError, ValueError, TypeError):
            pass

    def _refresh_series_combo(self):
        if hasattr(self, 'series_combo'):
            try:
                self.series_combo.configure(values=list_series_names())
            except TclError:
                pass

    def _clear_or_delete_series(self):
        if getattr(self, '_busy', False):
            return
        name = self.translator_series.get().strip()
        if not name:
            return
        saved_names = list_series_names()
        if any(s.casefold() == name.casefold() for s in saved_names):
            if messagebox.askyesno(
                'Bộ nhớ bộ phim',
                f'Xóa bộ nhớ nhân vật & xưng hô đã lưu của bộ "{name}"?\n\n'
                '(Chọn Không để chỉ bỏ chọn bộ phim này cho lần chạy tới mà vẫn giữ dữ liệu đã lưu.)',
                parent=self,
            ):
                delete_series_memory(name)
                self._refresh_series_combo()
                self.append(f'Đã xóa bộ nhớ bộ phim "{name}".')
        self.translator_series.set('')
        self._persist_settings()

    def _select_music_mode(self, mode: str):
        if mode not in MUSIC_MODES:
            return
        self.music_mode.set(mode)
        self.keep.set(mode != 'off')
        self._sync_music_pills()
        self._persist_settings()

    def _sync_music_pills(self):
        current = self.music_mode.get()
        for val, btn in self._music_pills.items():
            if val == current:
                color = THEME['success'] if val == 'fast' else THEME['cyan']
                bg = THEME['success_soft'] if val == 'fast' else THEME['accent_soft']
                btn.configure(bg_color=bg, hover_color=bg, fg_color=color, border_color=color)
            else:
                btn.configure(
                    bg_color=THEME['input_bg'], hover_color=THEME['btn'],
                    fg_color=THEME['muted'], border_color=THEME['input_border'],
                )

    def _select_provider(self, provider: str):
        if provider not in TRANSLATOR_PROVIDERS:
            return
        self._stash_current_provider()
        self._active_provider = provider
        self.translator.set(provider)
        saved = self._provider_configs.get(provider, PROVIDER_DEFAULTS[provider])
        self.translator_model.set(saved.get('model') or PROVIDER_DEFAULTS[provider]['model'])
        self.translator_base_url.set(saved.get('base_url') or PROVIDER_DEFAULTS[provider]['base_url'])
        self.translator_api_key.set(saved.get('api_key', ''))
        self._sync_translator_ui()
        self._persist_settings()

    def _select_style(self, style_key: str):
        if style_key not in TRANSLATION_STYLES:
            return
        self.translator_style.set(style_key)
        self._sync_translator_ui()
        self._persist_settings()

    def _toggle_api_key_visibility(self):
        self._show_api_key = not self._show_api_key
        self._apikey_entry.configure(show='' if self._show_api_key else '•')
        self._eye_btn.configure(text='Ẩn' if self._show_api_key else 'Hiện')

    def _sync_translator_ui(self):
        prov = self._active_provider
        for key, btn in self._provider_pills.items():
            if key == prov:
                btn.configure(
                    bg_color=THEME['accent_soft'], hover_color='#1E3A8A',
                    fg_color=THEME['cyan'], border_color=THEME['cyan'],
                )
            else:
                btn.configure(
                    bg_color=THEME['input_bg'], hover_color=THEME['btn'],
                    fg_color=THEME['muted'], border_color=THEME['input_border'],
                )
        cur_style = self.translator_style.get()
        for key, btn in self._style_pills.items():
            if key == cur_style:
                btn.configure(
                    bg_color=THEME['accent_soft'], hover_color='#1E3A8A',
                    fg_color=THEME['cyan'], border_color=THEME['cyan'],
                )
            else:
                btn.configure(
                    bg_color=THEME['input_bg'], hover_color=THEME['btn'],
                    fg_color=THEME['muted'], border_color=THEME['input_border'],
                )

        self._url_box.pack_forget()
        self._apikey_row.pack_forget()
        if hasattr(self, '_context_row'):
            self._context_row.pack_forget()
        self._trans_fields_frame.pack_forget()

        if prov == 'marian':
            self._translator_hint_var.set('Offline cổ điển, không cần API key (dịch từng câu, không theo ngữ cảnh cả video).')
        else:
            self._trans_fields_frame.pack(fill='x', before=self._translator_hint_label)
            if prov in ('openai', 'ollama'):
                self._url_box.pack(side='left', fill='x', expand=True)
            if prov in ('gemini', 'openai'):
                self._apikey_row.pack(fill='x')
            if hasattr(self, '_context_row'):
                self._context_row.pack(fill='x', pady=(6, 0))
            hints = {
                'gemini': 'Phân tích cả video + xem khung hình & rà soát toàn bài · Bộ phim tự nhớ nhân vật/xưng hô qua từng tập.',
                'openai': 'Groq Free (qwen3.8-27b rất mạnh tiếng Trung · phân tích & rà soát bằng chữ) • Tự lưu cục bộ.',
                'ollama': '100% Offline & Miễn phí • Mở Ollama trên máy và chạy: ollama pull qwen2.5:7b',
            }
            self._translator_hint_var.set(hints.get(prov, ''))

    def test_translator(self):
        if self._test_worker and self._test_worker.is_alive():
            return
        self._persist_settings()
        provider = self._active_provider
        model = self.translator_model.get().strip()
        base_url = self.translator_base_url.get().strip()
        api_key = self.translator_api_key.get().strip()
        style = self.translator_style.get()
        if provider in ('gemini', 'openai') and not api_key:
            messagebox.showerror(
                'Kiểm tra bộ dịch',
                f'Chưa nhập API Key cho {TRANSLATOR_LABELS.get(provider, provider)}.\n'
                'Hãy dán API key miễn phí vào ô API Key trước khi kiểm tra.',
            )
            return
        self.testapibtn.configure(state='disabled', text='Đang thử…')
        self.status.set(f'Đang kiểm tra kết nối {TRANSLATOR_LABELS.get(provider, provider)}…')

        def job():
            try:
                msg = test_translator_connection(
                    provider, model=model, base_url=base_url, api_key=api_key, style=style,
                )
            except Exception as exc:
                self.events.put(('translator_tested', (False, str(exc))))
            else:
                self.events.put(('translator_tested', (True, msg)))

        self._test_worker = threading.Thread(target=job, daemon=True)
        self._test_worker.start()

    def _on_translator_tested(self, ok: bool, message: str):
        if hasattr(self, 'testapibtn'):
            self.testapibtn.configure(state='normal', text='✓ Test kết nối')
        if ok:
            self.status.set('Bộ dịch AI kết nối thành công!')
            self.append(message.replace('\n', ' · '))
            messagebox.showinfo('Kiểm tra bộ dịch AI', message)
        else:
            self.status.set('Kiểm tra bộ dịch thất bại.')
            self.append(f'Lỗi kiểm tra bộ dịch: {message}')
            messagebox.showerror('Kiểm tra bộ dịch AI', message)

    def _sync_whisper_pills(self):
        current = self.whisper.get()
        for val, btn in self._whisper_pills.items():
            if val == current:
                btn.configure(
                    bg_color=THEME['accent_soft'], hover_color='#1E3A8A',
                    fg_color=THEME['cyan'], border_color=THEME['cyan'],
                )
            else:
                btn.configure(
                    bg_color=THEME['input_bg'], hover_color=THEME['btn'],
                    fg_color=THEME['muted'], border_color=THEME['input_border'],
                )

    def _sync_slider_labels(self):
        try:
            self._music_pct_var.set(f'{int(round(float(self.music.get())))}%')
        except (TclError, ValueError, TypeError):
            pass
        try:
            m = int(self.mask.get())
            self._mask_pct_var.set('0% (tắt)' if m == 0 else f'{m}%')
        except (TclError, ValueError, TypeError):
            pass

    def _sync_progress_label(self):
        try:
            pct = max(0.0, min(100.0, float(self.progress.get())))
            self._pct_label_var.set(f'{pct:.0f}%')
        except (TclError, ValueError, TypeError):
            pass

    def _clear_placeholder(self):
        if getattr(self, '_placeholder_active', False) is True:
            self.sources.delete('1.0', END)
            self.sources.configure(fg=THEME['text'])
            self._placeholder_active = False

    def _restore_placeholder(self):
        if not self.sources.get('1.0', END).strip():
            self.sources.delete('1.0', END)
            self.sources.insert('1.0', PLACEHOLDER_TEXT)
            self.sources.configure(fg=THEME['dim'])
            self._placeholder_active = True
        self._update_source_count()

    def _update_source_count(self):
        if getattr(self, '_placeholder_active', False) is True:
            self._source_count_var.set('0 nguồn')
            return
        lines = [extract_source(line) for line in self.sources.get('1.0', END).splitlines()]
        count = len(dict.fromkeys(s for s in lines if s))
        self._source_count_var.set(f'{count} nguồn')

    def paste_clipboard(self):
        try:
            clip = self.clipboard_get().strip()
        except TclError:
            return
        if not clip:
            return
        self._clear_placeholder()
        existing = self.sources.get('1.0', END).strip()
        self.sources.insert(END, ('\n' if existing else '') + clip + '\n')
        self._update_source_count()

    def clear_sources(self):
        self._placeholder_active = False
        self.sources.delete('1.0', END)
        self._restore_placeholder()

    def pick(self):
        files = filedialog.askopenfilenames(filetypes=[('Video', '*.mp4 *.mkv *.mov *.avi *.webm *.flv *.m4v *.ts'), ('Tất cả', '*.*')])
        if files:
            self._clear_placeholder()
            self.sources.insert(END, ('\n' if self.sources.get('1.0', END).strip() else '') + '\n'.join(files) + '\n')
            self._update_source_count()

    def pick_out(self):
        path = filedialog.askdirectory()
        if path:
            self.output.set(path)

    def pick_cookies(self):
        path = filedialog.askopenfilename(filetypes=[('Cookies Netscape', '*.txt'), ('Tất cả', '*.*')])
        if path:
            self.cookies.set(path)

    def append(self, text):
        self.log.configure(state='normal')
        try:
            for line in str(text).splitlines():
                lower = line.lower()
                if line.startswith('--- Video'):
                    tag = 'video'
                elif 'lỗi' in lower or 'thất bại' in lower:
                    tag = 'err'
                elif 'cảnh báo' in lower:
                    tag = 'warn'
                elif any(k in lower for k in ('hoàn tất', 'thành công', 'sẵn sàng', 'đã áp dụng')):
                    tag = 'ok'
                else:
                    tag = 'info'
                self.log.insert(END, line + '\n', tag)
            # Keep a bounded preview. Detailed diagnostics stay in the video folder.
            self.log.delete('1.0', 'end - 1501 lines')
            self.log.delete('1.0', 'end - 250000 chars')
            self.log.see(END)
        finally:
            self.log.configure(state='disabled')

    def _toggle_tts_api_key_visibility(self):
        self._show_tts_api_key = not self._show_tts_api_key
        self._tts_apikey_entry.configure(show='' if self._show_tts_api_key else '•')
        self._tts_eye_btn.configure(text='Ẩn' if self._show_tts_api_key else 'Hiện')

    def _sync_tts_pills(self):
        current = self._active_tts_provider
        for val, btn in self._tts_pills.items():
            if val == current:
                if val == 'edge':
                    color, bg = THEME['success'], THEME['success_soft']
                elif val == 'vieneu':
                    color, bg = '#C4B5FD', '#2E1065'
                else:
                    color, bg = THEME['cyan'], THEME['accent_soft']
                btn.configure(bg_color=bg, hover_color=bg, fg_color=color, border_color=color)
            else:
                btn.configure(
                    bg_color=THEME['input_bg'], hover_color=THEME['btn'],
                    fg_color=THEME['muted'], border_color=THEME['input_border'],
                )

    def _sync_clone_buttons(self):
        if not hasattr(self, '_del_clone_btn'):
            return
        busy = bool(getattr(self, '_busy', False))
        prov = getattr(self, '_active_tts_provider', 'piper')
        self._import_clone_btn.configure(state='disabled' if busy else 'normal')
        self._rec_clone_btn.configure(state='disabled' if busy else 'normal')
        is_custom = False
        if prov == 'vieneu' and not busy:
            choices = getattr(self, '_vieneu_choices', [])
            idx = self.voice_menu.current()
            if 0 <= idx < len(choices) and choices[idx][0].startswith(CUSTOM_VOICE_PREFIX):
                is_custom = True
        self._del_clone_btn.configure(state='normal' if is_custom else 'disabled')

    def _select_tts_provider(self, provider: str, *, persist: bool = True, initial: bool = False, stash: bool = True):
        if provider not in TTS_PROVIDERS:
            return
        if not initial and stash:
            self._stash_current_tts()
        self._active_tts_provider = provider
        self.tts_provider.set(provider)
        self._sync_tts_pills()
        self._tts_apikey_row.pack_forget()
        if hasattr(self, '_clone_voice_row'):
            self._clone_voice_row.pack_forget()

        if provider == 'piper':
            saved_spk = self._piper_speaker
            self._speaker_hdr_var.set('Số')
            self.voice_menu.configure(values=[v.label for v in VOICES], state='readonly')
            v_idx = next((i for i, spec in enumerate(VOICES) if spec.key == self._piper_voice), 0)
            self.voice_menu.current(v_idx)
            self._voice_changed(persist=False)
            spk = saved_spk if 0 <= saved_spk < VOICES[v_idx].speakers else 0
            self._piper_speaker = spk
            self.speaker_menu.current(spk)
        elif provider == 'vieneu':
            choices = get_vieneu_voice_choices()
            self._vieneu_choices = choices
            saved = self._tts_provider_configs.get('vieneu', TTS_PROVIDER_DEFAULTS['vieneu'])
            self.voice_menu.configure(values=[label for _, label in choices], state='readonly')
            v_idx = next((i for i, (code, _) in enumerate(choices) if code == saved.get('voice')), 0)
            self.voice_menu.current(v_idx)
            self._speaker_hdr_var.set('Chế độ')
            self.speaker_menu.configure(
                values=[label for _, label in VIENEU_MODES],
                state='readonly',
            )
            m_idx = next((i for i, (code, _) in enumerate(VIENEU_MODES) if code == self._vieneu_mode), 0)
            self.speaker_menu.current(m_idx)
            self._clone_voice_row.pack(fill='x', pady=(3, 3), before=self.voice_note)
            self._sync_clone_buttons()
            self._update_online_voice_note()
        else:
            voices = TTS_VOICES_BY_PROVIDER[provider]
            saved = self._tts_provider_configs.get(provider, TTS_PROVIDER_DEFAULTS[provider])
            self.voice_menu.configure(values=[label for _, label in voices], state='readonly')
            v_idx = next((i for i, (code, _) in enumerate(voices) if code == saved.get('voice')), 0)
            self.voice_menu.current(v_idx)
            if provider == 'edge':
                self._speaker_hdr_var.set('Cao độ')
                self.speaker_menu.configure(
                    values=[f'{p:+d}Hz' if p else '0Hz' for p in VOICE_PITCHES],
                    state='readonly',
                )
                p_idx = min(range(len(VOICE_PITCHES)), key=lambda i: abs(VOICE_PITCHES[i] - self._tts_pitch))
                self.speaker_menu.current(p_idx)
            else:
                self._speaker_hdr_var.set('Số')
                self.speaker_menu.configure(values=['—'], state='disabled')
                self.speaker_menu.current(0)
                self._tts_key_label_var.set('FPT Key' if provider == 'fpt' else 'Token')
                self.tts_api_key.set(saved.get('api_key', ''))
                self._tts_apikey_row.pack(fill='x', pady=(3, 2), before=self.voice_note)
            self._update_online_voice_note()

        if persist:
            self._persist_settings()

    def _update_online_voice_note(self):
        prov = self._active_tts_provider
        notes = {
            'edge': 'Microsoft Edge Neural · 6 giọng miễn phí (không cần key) · Tự dự phòng giọng khác / Piper nếu Microsoft quá tải.',
            'vieneu': 'VieNeu-TTS Offline 0đ · Nạp 5–10s giọng của bạn (WAV/MP3/M4A) hoặc thu mic · Chọn Nano Nhanh nếu CPU yếu · Chỉ clone giọng có sự đồng ý.',
            'fpt': 'FPT.AI Voice Maker · 7 giọng Bắc/Trung/Nam (key miễn phí tại console.fpt.ai) · Tự lưu cục bộ.',
            'viettel': 'Viettel AI TTS · 16 giọng Bắc/Trung/Nam (token tại viettelai.vn/dashboard/token) · Tự lưu cục bộ.',
        }
        self.voice_note.configure(text=notes.get(prov, ''))

    def _import_custom_voice(self, source_path: str | Path | None = None, name: str | None = None):
        if getattr(self, '_busy', False):
            return
        if source_path is None:
            ext_pat = ' '.join(f'*{e}' for e in AUDIO_IMPORT_EXTS)
            source_path = filedialog.askopenfilename(
                title='Chọn file thu âm giọng mẫu (5–10 giây, phòng yên tĩnh)',
                filetypes=[('Âm thanh / Video', ext_pat), ('Tất cả', '*.*')],
            )
        if not source_path:
            return
        src = Path(source_path)
        if name is None:
            default_name = src.stem.replace('_', ' ').strip()[:40] or 'Giọng của tôi'
            name = simpledialog.askstring(
                'Đặt tên giọng mẫu',
                'Nhập tên cho hồ sơ giọng nói của bạn (ví dụ: Giọng của tôi, MC Review):\n'
                '(Lưu ý: chỉ nhân bản giọng của chính bạn hoặc người đã đồng ý.)',
                initialvalue=default_name,
                parent=self,
            )
        if not name or not str(name).strip():
            return
        try:
            profile = enroll_custom_voice(name, src)
        except Exception as exc:
            messagebox.showerror('Nạp giọng mẫu', str(exc), parent=self)
            return
        voice_id = f'{CUSTOM_VOICE_PREFIX}{profile["id"]}'
        self._tts_provider_configs['vieneu'] = {'voice': voice_id, 'api_key': ''}
        self._select_tts_provider('vieneu', persist=True, stash=False)
        tip = ' (nên dùng đoạn 4–8s để giống nhất)' if profile['duration'] < 3.0 else ''
        msg = f'✓ Đã nạp giọng mẫu "{profile["name"]}" ({profile["duration"]:.1f}s){tip} — bấm ▶ Nghe thử để kiểm tra!'
        self.status.set(msg)
        self.append(msg)

    def _record_custom_voice_dialog(self):
        if getattr(self, '_busy', False):
            return
        win = Toplevel(self)
        win.title('Thu âm giọng mẫu — Clone giọng Offline (VieNeu-TTS)')
        win.geometry('480x320')
        win.resizable(False, False)
        win.configure(bg=THEME['bg'])
        _enable_windows_polish(win)

        outer = Frame(win, bg=THEME['bg'], padx=16, pady=14)
        outer.pack(fill='both', expand=True)
        Label(
            outer, text='🎙 Thu âm 5–8 giây giọng của bạn',
            bg=THEME['bg'], fg=THEME['cyan'], font=(UI_FONT, 11, 'bold'),
        ).pack(anchor='w', pady=(0, 6))
        Label(
            outer,
            text='Đọc tự nhiên, rõ chữ câu mẫu dưới đây trong phòng yên tĩnh (không ồn quạt/nhạc nền):',
            bg=THEME['bg'], fg=THEME['muted'], font=(UI_FONT, 8), wraplength=440, justify='left',
        ).pack(anchor='w', pady=(0, 6))
        sample_box = Frame(outer, bg=THEME['card'], padx=10, pady=8, highlightbackground=THEME['border'], highlightthickness=1)
        sample_box.pack(fill='x', pady=(0, 8))
        Label(
            sample_box,
            text='“Xin chào mọi người, hôm nay trời thật đẹp và tôi đang thu âm giọng nói tiếng Việt tự nhiên của chính mình để lồng tiếng trên DoRa Studio.”',
            bg=THEME['card'], fg=THEME['text'], font=(UI_FONT, 9, 'italic'), wraplength=420, justify='left',
        ).pack(anchor='w')

        name_row = Frame(outer, bg=THEME['bg'])
        name_row.pack(fill='x', pady=(0, 8))
        Label(name_row, text='Tên giọng:', bg=THEME['bg'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 6))
        name_var = StringVar(value='Giọng của tôi')
        n_wrap, _ = self._styled_entry(name_row, name_var)
        n_wrap.pack(side='left', fill='x', expand=True)

        timer_var = StringVar(value='Sẵn sàng · Bấm "Bắt đầu thu" rồi đọc (tự dừng sau 10 giây)')
        Label(outer, textvariable=timer_var, bg=THEME['bg'], fg='#FCD34D', font=(UI_FONT, 9, 'bold')).pack(anchor='w', pady=(0, 10))

        recorder = WindowsMicRecorder()
        state = {'recording': False, 'start_ts': 0.0, 'after_id': None}
        tmp_dir = Path(tempfile.mkdtemp(prefix='DoRa-mic-'))
        raw_wav = tmp_dir / 'mic_capture.wav'

        def _cleanup():
            if state['after_id']:
                try:
                    win.after_cancel(state['after_id'])
                except TclError:
                    pass
                state['after_id'] = None
            recorder.abort()
            try:
                raw_wav.unlink(missing_ok=True)
                tmp_dir.rmdir()
            except OSError:
                pass

        def _on_close():
            _cleanup()
            win.destroy()

        def _finish_save():
            if not state['recording']:
                return
            state['recording'] = False
            if state['after_id']:
                try:
                    win.after_cancel(state['after_id'])
                except TclError:
                    pass
                state['after_id'] = None
            try:
                saved = recorder.stop_and_save(raw_wav)
                profile = enroll_custom_voice(name_var.get().strip() or 'Giọng của tôi', saved)
            except Exception as exc:
                messagebox.showerror('Thu âm giọng mẫu', str(exc), parent=win)
                rec_btn.configure(state='normal')
                stop_btn.configure(state='disabled')
                timer_var.set('Thu âm chưa thành công — thử lại hoặc dùng nút "📂 Nạp thu âm".')
                return
            _cleanup()
            win.destroy()
            voice_id = f'{CUSTOM_VOICE_PREFIX}{profile["id"]}'
            self._tts_provider_configs['vieneu'] = {'voice': voice_id, 'api_key': ''}
            self._select_tts_provider('vieneu', persist=True, stash=False)
            msg = f'✓ Đã thu & lưu giọng "{profile["name"]}" ({profile["duration"]:.1f}s) — bấm ▶ Nghe thử!'
            self.status.set(msg)
            self.append(msg)

        def _tick():
            if not state['recording']:
                return
            elapsed = time.monotonic() - state['start_ts']
            timer_var.set(f'🔴 Đang thu âm… {elapsed:.1f}s / 10.0s (nên đọc 5–8 giây rồi bấm Dừng & Lưu)')
            if elapsed >= 10.0:
                _finish_save()
                return
            state['after_id'] = win.after(100, _tick)

        def _start_rec():
            try:
                recorder.start()
            except Exception as exc:
                messagebox.showerror('Thu âm micro', str(exc), parent=win)
                return
            state['recording'] = True
            state['start_ts'] = time.monotonic()
            rec_btn.configure(state='disabled')
            stop_btn.configure(state='normal')
            _tick()

        btn_row = Frame(outer, bg=THEME['bg'])
        btn_row.pack(fill='x')
        rec_btn = ModernButton(
            btn_row, text='🎙 Bắt đầu thu', command=_start_rec,
            width=126, height=34, radius=8, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['bg'],
            bg_color=THEME['accent'], hover_color=THEME['accent_hover'], fg_color='#FFFFFF',
        )
        rec_btn.pack(side='left', padx=(0, 8))
        stop_btn = ModernButton(
            btn_row, text='⏹ Dừng & Lưu', command=_finish_save, state='disabled',
            width=126, height=34, radius=8, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['bg'],
            bg_color=THEME['success_soft'], hover_color='#065F46', fg_color='#6EE7B7', border_color='#047857',
        )
        stop_btn.pack(side='left')
        ModernButton(
            btn_row, text='Đóng', command=_on_close,
            width=78, height=34, radius=8, font=(UI_FONT, 9), parent_bg=THEME['bg'],
        ).pack(side='right')

        win.protocol('WM_DELETE_WINDOW', _on_close)
        win.transient(self)
        win.lift()

    def _delete_selected_custom_voice(self):
        if getattr(self, '_busy', False) or self._active_tts_provider != 'vieneu':
            return
        choices = getattr(self, '_vieneu_choices', [])
        idx = self.voice_menu.current()
        if not (0 <= idx < len(choices)):
            return
        code, label = choices[idx]
        if not code.startswith(CUSTOM_VOICE_PREFIX):
            return
        if not messagebox.askyesno(
            'Xóa giọng mẫu',
            f'Xóa hồ sơ giọng mẫu "{label}" khỏi máy?',
            parent=self,
        ):
            return
        if delete_custom_voice(code):
            next_choices = get_vieneu_voice_choices()
            self._tts_provider_configs['vieneu'] = {'voice': next_choices[0][0], 'api_key': ''}
            self._select_tts_provider('vieneu', persist=True, stash=False)
            self.append(f'Đã xóa hồ sơ giọng mẫu {label}.')

    def _speaker_or_pitch_changed(self, event=None):
        self._stash_current_tts()
        self._persist_settings()

    def _voice_changed(self, event=None, *, persist: bool = True):
        prov = getattr(self, '_active_tts_provider', 'piper')
        if prov == 'piper':
            spec = VOICES[self.voice_menu.current()]
            self._piper_voice = spec.key
            self._piper_speaker = 0
            self.speaker_menu.configure(values=[f'{n:02d}' for n in range(1, spec.speakers + 1)],
                                        state='readonly' if spec.speakers > 1 else 'disabled')
            self.speaker_menu.current(0)
            self.voice_note.configure(text=f'{spec.speakers} người đọc · {spec.note}')
        else:
            self._stash_current_tts()
            if prov == 'vieneu':
                self._sync_clone_buttons()
            self._update_online_voice_note()
        if persist:
            self._persist_settings()

    def _voice_options(self):
        prov = getattr(self, '_active_tts_provider', 'piper')
        speed_idx = self.speed_menu.current() if hasattr(self, 'speed_menu') else -1
        speed = normalize_voice_speed(VOICE_SPEEDS[speed_idx] if 0 <= speed_idx < len(VOICE_SPEEDS) else 1.0)
        if prov == 'piper':
            index = self.voice_menu.current()
            if not 0 <= index < len(VOICES):
                raise ValueError('Hãy chọn một giọng tiếng Việt.')
            speaker = self.speaker_menu.current()
            spec = select_voice(VOICES[index].key, speaker)
            return dict(voice=spec.key, speaker_id=speaker, voice_speed=speed)
        if prov == 'vieneu':
            choices = getattr(self, '_vieneu_choices', None) or get_vieneu_voice_choices()
            index = self.voice_menu.current()
            if not 0 <= index < len(choices):
                raise ValueError('Hãy chọn một giọng mẫu hoặc giọng dựng sẵn VieNeu.')
            voice_code = choices[index][0]
            m_idx = self.speaker_menu.current()
            v_mode = VIENEU_MODES[m_idx][0] if 0 <= m_idx < len(VIENEU_MODES) else self._vieneu_mode
            return dict(
                voice=getattr(self, '_piper_voice', VOICES[0].key),
                speaker_id=getattr(self, '_piper_speaker', 0),
                voice_speed=speed,
                tts_provider='vieneu',
                tts_voice=voice_code,
                tts_pitch=DEFAULT_VOICE_PITCH,
                tts_api_key='',
                vieneu_mode=normalize_vieneu_mode(v_mode),
            )
        voices = TTS_VOICES_BY_PROVIDER[prov]
        index = self.voice_menu.current()
        if not 0 <= index < len(voices):
            raise ValueError('Hãy chọn một giọng tiếng Việt.')
        voice_code = voices[index][0]
        pitch = DEFAULT_VOICE_PITCH
        if prov == 'edge':
            p_idx = self.speaker_menu.current()
            pitch = VOICE_PITCHES[p_idx] if 0 <= p_idx < len(VOICE_PITCHES) else DEFAULT_VOICE_PITCH
        tts_key = self.tts_api_key.get().strip() if prov in ('fpt', 'viettel') else ''
        if prov == 'fpt' and not tts_key:
            raise ValueError('Chưa nhập API Key FPT.AI. Lấy key miễn phí tại console.fpt.ai rồi dán vào ô FPT Key.')
        if prov == 'viettel' and not tts_key:
            raise ValueError('Chưa nhập Token Viettel AI. Lấy token tại viettelai.vn/dashboard/token rồi dán vào ô Token.')
        return dict(
            voice=getattr(self, '_piper_voice', VOICES[0].key),
            speaker_id=getattr(self, '_piper_speaker', 0),
            voice_speed=speed,
            tts_provider=prov,
            tts_voice=voice_code,
            tts_pitch=normalize_voice_pitch(pitch),
            tts_api_key=tts_key,
        )

    def _voice_busy(self, busy):
        self._busy = busy
        self.listen_btn.configure(state='disabled' if busy else 'normal')
        self.voice_menu.configure(state='disabled' if busy else 'readonly')
        if hasattr(self, 'speed_menu'):
            self.speed_menu.configure(state='disabled' if busy else 'readonly')
        if hasattr(self, 'series_combo'):
            self.series_combo.configure(state='disabled' if busy else 'normal')
        if hasattr(self, '_series_del_btn'):
            self._series_del_btn.configure(state='disabled' if busy else 'normal')
        if hasattr(self, '_context_entry'):
            self._context_entry.configure(state='disabled' if busy else 'normal')
        for btn in getattr(self, '_tts_pills', {}).values():
            btn.configure(state='disabled' if busy else 'normal')
        if hasattr(self, '_tts_apikey_entry'):
            self._tts_apikey_entry.configure(state='disabled' if busy else 'normal')
        self._sync_clone_buttons()
        prov = getattr(self, '_active_tts_provider', 'piper')
        if prov == 'piper':
            multiple = VOICES[self.voice_menu.current()].speakers > 1
            self.speaker_menu.configure(state='readonly' if multiple and not busy else 'disabled')
        elif prov in ('edge', 'vieneu'):
            self.speaker_menu.configure(state='readonly' if not busy else 'disabled')
        else:
            self.speaker_menu.configure(state='disabled')

    def _video_options(self):
        raw_sources = '' if getattr(self, '_placeholder_active', False) is True else self.sources.get('1.0', END)
        lines = raw_sources.splitlines()
        cleaned_sources = (extract_source(line) for line in lines)
        sources = list(dict.fromkeys(source for source in cleaned_sources if source))
        output = self.output.get().strip().strip('"').strip()
        if not sources or not output:
            raise ValueError('Nhập ít nhất một nguồn và thư mục kết quả.')
        music, mask = float(self.music.get()), int(self.mask.get())
        if not 0 <= music <= 100 or not 0 <= mask <= 40:
            raise ValueError('Nhạc nền 0–100%, vùng che 0–40%.')
        raw_cookies = self.cookies.get()
        cookies_text = raw_cookies.strip().strip('"').strip() if isinstance(raw_cookies, str) else ''
        cookies_path = Path(cookies_text).expanduser() if cookies_text else None
        if cookies_path and not cookies_path.is_file():
            raise ValueError(f'File cookies không tồn tại: {cookies_path}')
        raw_translator = self.translator.get() if hasattr(self, 'translator') else 'marian'
        translator = raw_translator.strip().lower() if isinstance(raw_translator, str) else 'marian'
        if translator not in TRANSLATOR_PROVIDERS:
            translator = 'marian'
        raw_style = self.translator_style.get() if hasattr(self, 'translator_style') else 'movie'
        translator_style = raw_style if isinstance(raw_style, str) and raw_style in TRANSLATION_STYLES else 'movie'
        raw_model = self.translator_model.get() if hasattr(self, 'translator_model') else ''
        translator_model = raw_model.strip() if isinstance(raw_model, str) else ''
        raw_url = self.translator_base_url.get() if hasattr(self, 'translator_base_url') else ''
        translator_base_url = raw_url.strip() if isinstance(raw_url, str) else ''
        raw_key = self.translator_api_key.get() if hasattr(self, 'translator_api_key') else ''
        translator_api_key = raw_key.strip() if isinstance(raw_key, str) else ''
        raw_ctx = self.translator_context.get() if hasattr(self, 'translator_context') else ''
        translator_context = raw_ctx.strip() if isinstance(raw_ctx, str) else ''
        raw_series = self.translator_series.get() if hasattr(self, 'translator_series') else ''
        translator_series = raw_series.strip() if isinstance(raw_series, str) else ''
        raw_vision = self.translator_vision.get() if hasattr(self, 'translator_vision') else True
        translator_vision = raw_vision if isinstance(raw_vision, bool) else True
        raw_proof = self.translator_proofread.get() if hasattr(self, 'translator_proofread') else True
        translator_proofread = raw_proof if isinstance(raw_proof, bool) else True
        raw_review = self.review_subtitles.get() if hasattr(self, 'review_subtitles') else False
        review_subtitles = raw_review if isinstance(raw_review, bool) else False
        if translator in ('gemini', 'openai') and not translator_api_key:
            raise ValueError(
                f'Chưa nhập API Key cho {TRANSLATOR_LABELS.get(translator, translator)}. '
                'Hãy dán API key miễn phí (hoặc chọn Ollama Local / MarianMT).'
            )
        raw_music_mode = self.music_mode.get() if hasattr(self, 'music_mode') else None
        music_mode = raw_music_mode if isinstance(raw_music_mode, str) and raw_music_mode in MUSIC_MODES else ('demucs' if self.keep.get() else 'off')
        keep_music = music_mode != 'off'
        raw_keep_res = self.keep_resolution.get() if hasattr(self, 'keep_resolution') else False
        keep_resolution = raw_keep_res if isinstance(raw_keep_res, bool) else False
        raw_hw = self.hw_encode.get() if hasattr(self, 'hw_encode') else True
        hw_encode = raw_hw if isinstance(raw_hw, bool) else True
        tool('ffmpeg')
        tool('ffprobe')
        return sources, dict(output=Path(output).expanduser(), whisper=self.whisper.get(),
                             keep_music=keep_music, music_mode=music_mode,
                             music_volume=music / 100, mask_percent=mask,
                             cookies_file=cookies_path, burn=bool(self.burn.get()),
                             keep_resolution=keep_resolution, hw_encode=hw_encode,
                             translator=translator,
                             translator_model=translator_model,
                             translator_base_url=translator_base_url,
                             translator_style=translator_style,
                             translator_api_key=translator_api_key,
                             translator_context=translator_context,
                             translator_series=translator_series,
                             translator_vision=translator_vision,
                             translator_proofread=translator_proofread,
                             review_subtitles=review_subtitles,
                             export_clean=bool(self.export_clean.get()), **self._voice_options())

    def start(self, *, preview=False):
        if getattr(self, '_busy', False) is True or (self.worker and self.worker.is_alive()):
            return
        try:
            if preview:
                config = Config(source='', output=DATA, **self._voice_options())
                target, args, thread_kwargs = run_voice_preview, (config,), {}
            else:
                target, args = run_batch, self._video_options()
                thread_kwargs = (
                    {'review_request': self._request_subtitle_review}
                    if args[1].get('review_subtitles')
                    else {}
                )
        except Exception as exc:
            messagebox.showerror('Cấu hình', str(exc))
            return
        if isinstance(getattr(self, '_provider_configs', None), dict):
            self._persist_settings()
        self.stop.clear()
        self.startbtn.configure(state='disabled')
        self.stopbtn.configure(state='normal')
        self._voice_busy(True)
        self.updatebtn.configure(state='disabled')
        if not preview:
            self.progress.set(0)
            self.last = None
            self.stepper.set_state(0)
        try:
            if thread_kwargs:
                self.worker = threading.Thread(
                    target=target, args=(*args, self.stop, self.events.put), kwargs=thread_kwargs, daemon=True,
                )
            else:
                self.worker = threading.Thread(target=target, args=(*args, self.stop, self.events.put), daemon=True)
            self.worker.start()
        except (RuntimeError, OSError, MemoryError) as exc:
            self.worker = None
            self._voice_busy(False)
            self.updatebtn.configure(state='normal')
            self.startbtn.configure(state='normal')
            self.stopbtn.configure(state='disabled')
            self.status.set('Không thể bắt đầu xử lý.')
            messagebox.showerror('DoRa Studio', f'Không khởi tạo được luồng xử lý. Chi tiết: {exc}')
            return
        self.status.set('Đang chuẩn bị giọng…' if preview else 'Đang xử lý…')

    def cancel(self):
        self.stop.set()
        self.stopbtn.configure(state='disabled')
        self.status.set('Đang dừng tác vụ…')
        pending = getattr(self, '_pending_review', None)
        if pending is not None:
            evt, result = pending
            result['approved'] = False
            evt.set()
        win = getattr(self, '_review_win', None)
        if win is not None:
            try:
                if win.winfo_exists():
                    win.destroy()
            except TclError:
                pass
            self._review_win = None

    def _request_subtitle_review(self, dest: Path, index: int, total: int) -> bool:
        done_evt = threading.Event()
        result = {'approved': False}
        self._pending_review = (done_evt, result)
        self.events.put(('review_subtitles', (dest, index, total, done_evt, result)))
        try:
            while not done_evt.wait(0.1):
                if self.stop.is_set():
                    return False
            return bool(result.get('approved')) and not self.stop.is_set()
        finally:
            self._pending_review = None

    def _open_subtitle_review_dialog(self, dest: Path, index: int, total: int, done_evt: threading.Event, result: dict):
        if self.stop.is_set():
            result['approved'] = False
            done_evt.set()
            return
        transcript_path = Path(dest) / 'transcript.json'
        try:
            rows = Pipeline._read_rows(transcript_path)
        except Exception as exc:
            self.append(f'Không mở được bảng sửa phụ đề ({exc}), tự tiếp tục lồng tiếng…')
            result['approved'] = True
            done_evt.set()
            return
        if not rows:
            result['approved'] = True
            done_evt.set()
            return

        bible: dict = {}
        bible_path = Path(dest) / '_work' / 'script_bible.json'
        if bible_path.is_file():
            try:
                loaded_bible = json.loads(bible_path.read_text(encoding='utf-8'))
                if isinstance(loaded_bible, dict):
                    bible = loaded_bible
            except (OSError, ValueError):
                bible = {}

        win = Toplevel(self)
        self._review_win = win
        win.title(f'Xem & Sửa phụ đề — Video {index}/{total} ({len(rows)} câu)')
        win.geometry('1020x660')
        win.minsize(820, 520)
        win.configure(bg=THEME['bg'])
        _enable_windows_polish(win)

        finished = {'done': False}
        selected_idx = {'i': 0}

        def finish(approved: bool):
            if finished['done']:
                return
            finished['done'] = True
            if approved:
                commit_current_edit()
                try:
                    Pipeline.save_translated(Path(dest), rows)
                except Exception as exc:
                    finished['done'] = False
                    messagebox.showerror('Lưu phụ đề', f'Không lưu được phụ đề đã sửa: {exc}', parent=win)
                    return
            result['approved'] = approved
            self._review_win = None
            try:
                if win.winfo_exists():
                    win.destroy()
            except TclError:
                pass
            done_evt.set()

        outer = Frame(win, bg=THEME['bg'], padx=14, pady=12)
        outer.pack(fill='both', expand=True)

        # Header + optional Script Bible preview
        head = Frame(outer, bg=THEME['bg'])
        head.pack(fill='x', pady=(0, 8))
        Label(
            head,
            text=f'Xem & chỉnh sửa phụ đề tiếng Việt trước khi lồng tiếng ({len(rows)} câu)',
            bg=THEME['bg'], fg=THEME['text'], font=(UI_FONT, 11, 'bold'),
        ).pack(side='left')
        Label(
            head,
            text='Mẹo: Bấm vào từng câu để sửa bên dưới · Ctrl+Enter lưu & qua câu tiếp',
            bg=THEME['bg'], fg=THEME['muted'], font=(UI_FONT, 8),
        ).pack(side='right')

        bible_bits = []
        if bible.get('summary'):
            bible_bits.append(f"Bối cảnh: {bible['summary']}")
        rules = bible.get('pronoun_rules')
        if isinstance(rules, list) and rules:
            bible_bits.append('Xưng hô: ' + ' • '.join(str(r) for r in rules[:4]))
        if bible_bits:
            info_wrap = Frame(outer, bg=THEME['border'], padx=1, pady=1)
            info_wrap.pack(fill='x', pady=(0, 8))
            info_inner = Frame(info_wrap, bg=THEME['card'], padx=10, pady=6)
            info_inner.pack(fill='x')
            info_lbl = Label(
                info_inner, text='\n'.join(bible_bits), bg=THEME['card'], fg=THEME['cyan'],
                font=(UI_FONT, 8), anchor='w', justify='left', wraplength=960,
            )
            info_lbl.pack(fill='x')
            info_lbl.bind('<Configure>', lambda e, l=info_lbl: l.configure(wraplength=max(1, e.width - 4)))

        # Quick Find & Replace bar (ideal for fixing a pronoun or character name across all lines!)
        fr_row = Frame(outer, bg=THEME['card'], padx=10, pady=7)
        fr_row.pack(fill='x', pady=(0, 8))
        find_var = StringVar()
        repl_var = StringVar()
        fr_msg_var = StringVar(value='')
        Label(fr_row, text='Tìm:', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 5))
        f_wrap, _ = self._styled_entry(fr_row, find_var)
        f_wrap.pack(side='left', fill='x', expand=True, padx=(0, 8))
        Label(fr_row, text='Thay bằng:', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 5))
        r_wrap, _ = self._styled_entry(fr_row, repl_var)
        r_wrap.pack(side='left', fill='x', expand=True, padx=(0, 8))

        def _fmt_time(sec: float) -> str:
            m, s = divmod(max(0.0, sec), 60.0)
            return f'{int(m):02d}:{s:04.1f}'

        def _row_values(idx: int) -> tuple[str, str, str, str]:
            seg = rows[idx]
            dur = max(0.2, seg.end - seg.start)
            return (
                str(idx + 1),
                f'{_fmt_time(seg.start)}–{_fmt_time(seg.end)} ({dur:.1f}s)',
                seg.zh,
                seg.vi,
            )

        def _row_tags(idx: int) -> tuple[str, ...]:
            seg = rows[idx]
            dur = max(0.2, seg.end - seg.start)
            max_w = max(3, min(42, round(dur * 3.8)))
            words = len(seg.vi.split())
            return ('long',) if words > max_w + 3 else ()

        # Main bilingual table
        tree_wrap = Frame(outer, bg=THEME['border'], padx=1, pady=1)
        tree_wrap.pack(fill='both', expand=True, pady=(0, 8))
        cols = ('id', 'time', 'zh', 'vi')
        tree = ttk.Treeview(tree_wrap, columns=cols, show='headings', style='Dark.Treeview', selectmode='browse')
        for col, caption, width, stretch in (
            ('id', '#', 42, False),
            ('time', 'Thời gian', 135, False),
            ('zh', 'Tiếng Trung (gốc)', 340, True),
            ('vi', 'Tiếng Việt (sẽ lồng tiếng)', 450, True),
        ):
            tree.heading(col, text=caption)
            tree.column(col, width=width, stretch=stretch)
        tree.tag_configure('long', foreground='#FCD34D')
        for idx in range(len(rows)):
            tree.insert('', END, iid=str(idx), values=_row_values(idx), tags=_row_tags(idx))
        bar = ttk.Scrollbar(tree_wrap, command=tree.yview, style='Dark.Vertical.TScrollbar')
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        tree.pack(side='left', fill='both', expand=True)

        # Bottom live editor pane
        edit_card = Frame(outer, bg=THEME['card'], padx=12, pady=9)
        edit_card.pack(fill='x', pady=(0, 10))
        meta_var = StringVar(value='')
        zh_var = StringVar(value='')
        Label(edit_card, textvariable=meta_var, bg=THEME['card'], fg=THEME['cyan'], font=(UI_FONT, 8, 'bold')).pack(anchor='w')
        zh_lbl = Label(edit_card, textvariable=zh_var, bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 9), anchor='w', justify='left', wraplength=940)
        zh_lbl.pack(fill='x', pady=(2, 5))
        zh_lbl.bind('<Configure>', lambda e, l=zh_lbl: l.configure(wraplength=max(1, e.width - 4)))

        ed_row = Frame(edit_card, bg=THEME['card'])
        ed_row.pack(fill='x')
        ed_wrap = Frame(ed_row, bg=THEME['input_border'], padx=1, pady=1)
        ed_wrap.pack(side='left', fill='x', expand=True)
        editor = Text(
            ed_wrap, height=3, wrap='word', font=(UI_FONT, 10),
            bg=THEME['input_bg'], fg=THEME['text'], insertbackground=THEME['cyan'],
            relief='flat', bd=0, padx=8, pady=5, highlightthickness=0,
        )
        editor.pack(fill='both', expand=True)

        def load_row(idx: int):
            if not (0 <= idx < len(rows)):
                return
            selected_idx['i'] = idx
            seg = rows[idx]
            dur = max(0.2, seg.end - seg.start)
            max_w = max(3, min(42, round(dur * 3.8)))
            cur_w = len(seg.vi.split())
            warn = '  ⚠ Hơi dài so với thời lượng' if cur_w > max_w + 3 else ''
            meta_var.set(f'Câu #{idx + 1}/{len(rows)} · {_fmt_time(seg.start)} → {_fmt_time(seg.end)} ({dur:.1f}s · {cur_w}/{max_w} từ){warn}')
            zh_var.set(f'Trung: {seg.zh}')
            editor.delete('1.0', END)
            editor.insert('1.0', seg.vi)

        def commit_current_edit():
            idx = selected_idx['i']
            if not (0 <= idx < len(rows)):
                return
            new_text = ' '.join(editor.get('1.0', END).splitlines()).strip()
            if new_text != rows[idx].vi:
                rows[idx].vi = new_text
                tree.item(str(idx), values=_row_values(idx), tags=_row_tags(idx))

        def on_select(_=None):
            sel = tree.selection()
            if not sel:
                return
            new_idx = int(sel[0])
            if new_idx != selected_idx['i']:
                commit_current_edit()
            load_row(new_idx)

        def save_and_next(_=None):
            commit_current_edit()
            nxt = min(len(rows) - 1, selected_idx['i'] + 1)
            tree.selection_set(str(nxt))
            tree.see(str(nxt))
            load_row(nxt)
            return 'break'

        def replace_all():
            needle = find_var.get()
            if not needle:
                return
            commit_current_edit()
            repl = repl_var.get()
            hits = 0
            for idx, seg in enumerate(rows):
                if needle in seg.vi:
                    count = seg.vi.count(needle)
                    seg.vi = seg.vi.replace(needle, repl)
                    hits += count
                    tree.item(str(idx), values=_row_values(idx), tags=_row_tags(idx))
            load_row(selected_idx['i'])
            fr_msg_var.set(f'Đã thay {hits} vị trí' if hits else 'Không tìm thấy')

        ModernButton(
            fr_row, text='Thay tất cả', command=replace_all,
            width=96, height=28, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'], border_color='#1E3A8A',
        ).pack(side='left')
        Label(fr_row, textvariable=fr_msg_var, bg=THEME['card'], fg='#6EE7B7', font=(UI_FONT, 8)).pack(side='left', padx=(8, 0))

        ModernButton(
            ed_row, text='Lưu &\nCâu tiếp →', command=save_and_next,
            width=96, height=58, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
        ).pack(side='right', padx=(8, 0))

        tree.bind('<<TreeviewSelect>>', on_select)
        editor.bind('<Control-Return>', save_and_next)
        editor.bind('<KeyRelease>', lambda e: commit_current_edit())

        # Bottom action buttons
        btns = Frame(outer, bg=THEME['bg'])
        btns.pack(fill='x')
        ModernButton(
            btns, text='Hủy xuất video (giữ SRT)', command=lambda: finish(False),
            width=185, height=38, radius=9, font=(UI_FONT, 9), parent_bg=THEME['bg'],
        ).pack(side='left')
        ModernButton(
            btns, text='▶  Tiếp tục lồng tiếng & Xuất video', command=lambda: finish(True),
            bg_color=THEME['accent'], hover_color=THEME['accent_hover'], fg_color='#FFFFFF',
            width=265, height=38, radius=9, font=(UI_FONT, 10, 'bold'), parent_bg=THEME['bg'],
        ).pack(side='right')

        tree.selection_set('0')
        load_row(0)
        win.protocol('WM_DELETE_WINDOW', lambda: finish(False))
        win.transient(self)
        win.lift()
        win.focus_force()

    def poll(self):
        try:
            values, lines = self.events.drain()
            if 'path' in values:
                self.last = Path(values['path'])
            if 'review_subtitles' in values:
                self._open_subtitle_review_dialog(*values['review_subtitles'])
            if 'done' in values:
                self._voice_busy(False)
                self._refresh_series_combo()
                self.startbtn.configure(state='normal')
                self.stopbtn.configure(state='disabled')
                if hasattr(self, 'updatebtn') and getattr(self, '_t2v_busy', False) is not True:
                    self.updatebtn.configure(state='normal')
                done_text = values['done']
                self.status.set(done_text)
                lines.append(done_text)
                if hasattr(self, 'stepper'):
                    if '0 lỗi' in done_text and not done_text.startswith('Đã dừng'):
                        self.stepper.set_state(len(PIPELINE_STEPS))
                    elif 'lỗi' in done_text and '0 lỗi' not in done_text:
                        self.stepper.set_state(max(0, getattr(self.stepper, '_active', 0)), failed=True)
            if 'progress' in values:
                self.progress.set(values['progress'])
            if 'done' not in values and 'status' in values and not self.stop.is_set():
                st = values['status']
                self.status.set(st)
                if hasattr(self, 'stepper'):
                    idx = _step_index_from_status(st)
                    if idx >= 0:
                        self.stepper.set_state(idx)
            if 'done' not in values and 'preview_status' in values and not self.stop.is_set():
                self.status.set(values['preview_status'])
            if lines:
                self.append('\n'.join(lines)[-65536:])
            if 'translator_tested' in values:
                self._on_translator_tested(*values['translator_tested'])
            if 'update_checked' in values and 'done' not in values:
                self._on_update_checked(*values['update_checked'])
            if 'update_applied' in values:
                self._on_update_applied(*values['update_applied'])
            if isinstance(getattr(self, '_t2v_queue', None), deque):
                self._drain_t2v_events()
        except (TclError, UnicodeError):
            self.report_callback_exception(*sys.exc_info())
        finally:
            if self.winfo_exists():
                self.poll_timer = self.after(100, self.poll)

    def _any_worker_busy(self) -> bool:
        dub_worker = getattr(self, 'worker', None)
        t2v_worker = getattr(self, '_t2v_worker', None)
        return bool(
            getattr(self, '_busy', False) is True
            or (dub_worker and dub_worker.is_alive())
            or getattr(self, '_t2v_busy', False) is True
            or (isinstance(t2v_worker, threading.Thread) and t2v_worker.is_alive())
        )

    def check_updates(self, manual=True):
        if self._any_worker_busy():
            if manual:
                messagebox.showinfo('Cập nhật', 'Hãy đợi tiến trình hiện tại hoàn tất hoặc bấm Dừng trước khi cập nhật.')
            return
        checker = getattr(self, 'update_check_worker', None)
        if checker and checker.is_alive():
            return
        if manual:
            if hasattr(self, 'updatebtn'):
                self.updatebtn.configure(state='disabled')
            self.status.set('Đang kiểm tra cập nhật…')

        def job():
            try:
                info = check_for_update()
            except Exception as exc:
                self.events.put(('update_checked', (manual, None, str(exc))))
            else:
                self.events.put(('update_checked', (manual, info, None)))

        self.update_check_worker = threading.Thread(target=job, daemon=True)
        self.update_check_worker.start()

    def _on_update_checked(self, manual, info, error):
        if self._any_worker_busy():
            return
        if hasattr(self, 'updatebtn'):
            self.updatebtn.configure(state='normal')
        if error:
            if manual:
                self.status.set('Kiểm tra cập nhật thất bại.')
                messagebox.showerror('Cập nhật', error)
            return
        if info is None:
            if manual:
                self.status.set('Sẵn sàng')
                messagebox.showinfo('Cập nhật', f'DoRa Studio v{APP_VERSION} đang là phiên bản mới nhất.')
            return
        if hasattr(self, 'updatebtn'):
            self.updatebtn.configure(
                text=f'★ v{info.new_version}',
                bg_color=THEME['warning'], hover_color=THEME['warning_hover'],
                fg_color='#0F172A', border_color=THEME['warning'],
            )
        if not manual:
            self.append(f'Có bản cập nhật mới v{info.new_version}. Bấm nút "★ v{info.new_version}" góc trên phải để nâng cấp.')
            return
        self.status.set(f'Có bản cập nhật mới v{info.new_version}')
        if info.mode == 'patch':
            size_text = f'~{max(1, round(info.size / 1024))} KB' if info.size else 'rất nhẹ'
            kind_text = f'Bản vá nhanh ({size_text}), không cần tải lại bộ cài đầy đủ.'
        else:
            size_text = f'~{info.size / 1048576:.1f} MB' if info.size else 'bộ cài đầy đủ'
            kind_text = f'Bản cập nhật kèm thư viện/runtime mới ({size_text}), sẽ tải và chạy bộ cài đặt.'
        prompt = f'Đã có DoRa Studio v{info.new_version} (hiện tại: v{info.current_version}).\n\n{kind_text}'
        if info.notes:
            prompt += f'\n\nThay đổi:\n{info.notes}'
        prompt += '\n\nBạn có muốn cập nhật ngay không?'
        if messagebox.askyesno('Cập nhật DoRa Studio', prompt):
            self._start_update(info)

    def _start_update(self, info):
        if self._any_worker_busy():
            return
        self._voice_busy(True)
        self.stop.clear()
        self.startbtn.configure(state='disabled')
        self.stopbtn.configure(state='normal')
        if hasattr(self, 'updatebtn'):
            self.updatebtn.configure(state='disabled')
        self.progress.set(0)
        label = 'Đang tải bản vá nhanh…' if info.mode == 'patch' else 'Đang tải bộ cài cập nhật…'
        self.status.set(label)
        self.append(f'Bắt đầu cập nhật lên v{info.new_version} ({info.mode})…')

        def job():
            try:
                if info.mode == 'patch':
                    result = apply_code_patch(
                        info,
                        progress=lambda p: self.events.put(('progress', p)),
                        stop=self.stop,
                    )
                else:
                    result = download_installer(
                        info,
                        progress=lambda p: self.events.put(('progress', p)),
                        stop=self.stop,
                    )
            except Cancelled as exc:
                self.events.put(('update_applied', ('cancelled', str(exc), None)))
            except Exception as exc:
                self.events.put(('update_applied', (info.mode, None, str(exc))))
            else:
                self.events.put(('update_applied', (info.mode, (info, result), None)))

        try:
            self.worker = threading.Thread(target=job, daemon=True)
            self.worker.start()
        except (RuntimeError, OSError, MemoryError) as exc:
            self.worker = None
            self._on_update_applied(info.mode, None, str(exc))

    def _on_update_applied(self, mode, payload, error):
        self._voice_busy(False)
        self.startbtn.configure(state='normal')
        self.stopbtn.configure(state='disabled')
        if hasattr(self, 'updatebtn'):
            self.updatebtn.configure(state='normal')
        if mode == 'cancelled':
            self.status.set(payload)
            self.append(payload)
            return
        if error:
            self.status.set('Cập nhật thất bại.')
            self.append(f'Lỗi cập nhật: {error}')
            messagebox.showerror('Cập nhật', error)
            return
        info, result = payload
        if mode == 'patch':
            self.status.set(f'Đã cập nhật lên v{info.new_version}.')
            self.append(f'Đã áp dụng bản vá v{info.new_version} ({len(result)} tệp). Đang khởi động lại…')
            messagebox.showinfo('Cập nhật thành công', f'Đã cập nhật lên DoRa Studio v{info.new_version}. Ứng dụng sẽ khởi động lại ngay.')
            try:
                relaunch_app()
            except Exception as exc:
                messagebox.showerror('Khởi động lại', f'Đã cập nhật xong nhưng không tự mở lại được: {exc}\nHãy mở lại DoRa Studio thủ công.')
                return
            self.destroy()
        elif mode == 'installer':
            self.status.set(f'Đã tải bộ cài v{info.new_version}.')
            self.append(f'Đang mở bộ cài đặt {result}…')
            messagebox.showinfo('Sẵn sàng cài đặt', f'Đã tải xong bộ cài v{info.new_version}. DoRa Studio sẽ đóng lại để trình cài đặt cập nhật.')
            try:
                launch_installer(result)
            except Exception as exc:
                messagebox.showerror('Cài đặt', f'Không chạy được bộ cài tại {result}: {exc}')
                return
            self.destroy()

    def open_output(self):
        try:
            if getattr(self, '_active_tab', 'dub') == 't2v':
                out_t2v = self.t2v_output.get().strip().strip('"').strip()
                p = self._t2v_last_dir or (Path(out_t2v).expanduser() if out_t2v else None)
                if not p:
                    raise ValueError('Chưa chọn thư mục xuất Text-to-Video.')
                p.mkdir(parents=True, exist_ok=True)
                open_path(p)
                return
            output = self.output.get().strip().strip('"').strip()
            if not self.last and not output:
                raise ValueError('Chưa chọn thư mục kết quả.')
            p = self.last or Path(output).expanduser()
            p.mkdir(parents=True, exist_ok=True)
            open_path(p)
        except Exception as exc:
            messagebox.showerror('Lỗi', str(exc))

    def preview(self):
        if getattr(self, '_active_tab', 'dub') == 't2v':
            target = self._t2v_last_merged
            if not (target and target.is_file()):
                for sc in self._t2v_scenes:
                    if sc.video_path and Path(sc.video_path).is_file():
                        target = Path(sc.video_path)
                        break
            if not (target and target.is_file()):
                messagebox.showinfo('Xem video', 'Chưa có video Text-to-Video nào hoàn thành trong phiên này.')
                return
            try:
                open_path(target)
            except Exception as exc:
                messagebox.showerror('Lỗi', str(exc))
            return
        if not self.last:
            messagebox.showinfo('Xem video', 'Chưa có kết quả thành công trong phiên này.')
            return
        try:
            target = self.last / 'video_vi_sub.mp4'
            if not target.is_file():
                target = self.last / 'video_vi_clean.mp4'
            if not target.is_file():
                raise FileNotFoundError('Không tìm thấy tệp video kết quả trong thư mục.')
            open_path(target)
        except Exception as exc:
            messagebox.showerror('Lỗi', str(exc))

    def history(self):
        try:
            # A busy writer must not freeze Tk or block the Stop button.
            with connect_history(timeout=0.1) as db:
                rows = db.execute(
                    "SELECT created, status, source, COALESCE(output,'') FROM jobs ORDER BY id DESC LIMIT 500"
                ).fetchall()
        except (sqlite3.Error, OSError) as exc:
            detail = f'Không mở được lịch sử xử lý: {exc}'
            if getattr(exc, 'sqlite_errorcode', None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
                detail = f'Lịch sử đang bận, hãy mở lại sau vài giây. Chi tiết: {exc}'
            messagebox.showerror('Lịch sử', detail, parent=self)
            return

        win = Toplevel(self)
        win.title('Lịch sử xử lý — DoRa Studio')
        win.geometry('960x460')
        win.configure(bg=THEME['bg'])
        _enable_windows_polish(win)

        body = Frame(win, bg=THEME['bg'], padx=14, pady=14)
        body.pack(fill='both', expand=True)
        cols = ('date', 'status', 'source', 'out')
        tree_wrap = Frame(body, bg=THEME['border'], padx=1, pady=1)
        tree_wrap.pack(fill='both', expand=True)
        tree = ttk.Treeview(tree_wrap, columns=cols, show='headings', style='Dark.Treeview')
        for col, caption, width in zip(cols, ['Thời gian UTC', 'Trạng thái', 'Nguồn', 'Thư mục kết quả'], [155, 105, 310, 340]):
            tree.heading(col, text=caption)
            tree.column(col, width=width)
        for row in rows:
            tree.insert('', END, values=row)
        bar = ttk.Scrollbar(tree_wrap, command=tree.yview, style='Dark.Vertical.TScrollbar')
        tree.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        tree.pack(side='left', fill='both', expand=True)

        def selected_folder() -> Path | None:
            if not tree.selection():
                return None
            p = tree.item(tree.selection()[0], 'values')[3]
            return Path(p) if p and Path(p).exists() else None

        def open_selected(_=None):
            folder = selected_folder()
            if folder:
                open_path(folder)

        def play_selected():
            folder = selected_folder()
            if not folder:
                return
            for name in ('video_vi_sub.mp4', 'video_vi_clean.mp4', 'final_merged.mp4'):
                if (folder / name).is_file():
                    open_path(folder / name)
                    return
            messagebox.showinfo('Xem video', 'Thư mục này chưa có tệp video hoàn chỉnh.', parent=win)

        tree.bind('<Double-1>', open_selected)
        btns = Frame(body, bg=THEME['bg'])
        btns.pack(fill='x', pady=(10, 0))
        ModernButton(
            btns, text='▶ Xem video', command=play_selected,
            bg_color=THEME['accent'], hover_color=THEME['accent_hover'], fg_color='#FFFFFF',
            width=120, height=34, radius=8, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['bg'],
        ).pack(side='right')
        ModernButton(
            btns, text='Mở thư mục', command=open_selected,
            width=116, height=34, radius=8, font=(UI_FONT, 9), parent_bg=THEME['bg'],
        ).pack(side='right', padx=(0, 8))

    # ==================== TAB SWITCHER & TEXT-TO-VIDEO STUDIO ====================

    def _switch_tab(self, tab_key: str):
        if tab_key not in ('dub', 't2v'):
            return
        self._active_tab = tab_key
        for key, btn in self._tab_pills.items():
            if key == tab_key:
                btn.configure(
                    bg_color=THEME['accent'], hover_color=THEME['accent_hover'],
                    fg_color='#FFFFFF', border_color=THEME['cyan'],
                )
            else:
                btn.configure(
                    bg_color=THEME['input_bg'], hover_color=THEME['btn'],
                    fg_color=THEME['muted'], border_color=THEME['input_bg'],
                )
        if tab_key == 'dub':
            self._t2v_frame.pack_forget()
            if not self._dub_frame.winfo_ismapped():
                self._dub_frame.pack(fill='both', expand=True)
        else:
            self._dub_frame.pack_forget()
            if not self._t2v_frame.winfo_ismapped():
                self._t2v_frame.pack(fill='both', expand=True)

    def _build_t2v_tab(self, parent: Frame):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        # Top 2-column setup row
        top_grid = Frame(parent, bg=THEME['bg'])
        top_grid.grid(row=0, column=0, sticky='ew', pady=(0, 8))
        top_grid.columnconfigure(0, weight=1, uniform='t2v_top')
        top_grid.columnconfigure(1, weight=1, uniform='t2v_top')

        # Top-Left Card: YouTube/Video Script -> AI Storyboard
        script_card, script_body = self._card(
            top_grid,
            'Kịch bản từ YouTube / Video → Chia cảnh AI',
            'Dán link YouTube hoặc chọn file video để tự đọc kịch bản & sinh chuỗi prompt nhiều cảnh',
            pady=8,
        )
        script_card.grid(row=0, column=0, sticky='nsew', padx=(0, 6))

        src_row = Frame(script_body, bg=THEME['card'])
        src_row.pack(fill='x', pady=(0, 6))
        src_wrap, _ = self._styled_entry(src_row, self.t2v_source_url)
        src_wrap.pack(side='left', fill='x', expand=True)
        ModernButton(
            src_row, text='Dán', command=self._t2v_paste_url,
            width=46, height=28, radius=7, font=(UI_FONT, 8), parent_bg=THEME['card'],
        ).pack(side='left', padx=(5, 0))
        ModernButton(
            src_row, text='File', command=self._t2v_pick_source_file,
            width=46, height=28, radius=7, font=(UI_FONT, 8), parent_bg=THEME['card'],
        ).pack(side='left', padx=(4, 0))

        opt_row = Frame(script_body, bg=THEME['card'])
        opt_row.pack(fill='x', pady=(0, 5))
        Label(opt_row, text='Số cảnh', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 4))
        self.t2v_count_combo = ttk.Combobox(
            opt_row, textvariable=self.t2v_scene_count, values=list(T2V_SCENE_COUNTS),
            width=8, state='readonly', font=(UI_FONT, 8), style='Voice.TCombobox',
        )
        self.t2v_count_combo.pack(side='left', padx=(0, 8))
        self.t2v_count_combo.bind('<<ComboboxSelected>>', lambda e: self._t2v_persist_settings())

        Label(opt_row, text='Phong cách', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 4))
        self._t2v_style_keys = list(T2V_VISUAL_STYLES.keys())
        self._t2v_style_labels = [T2V_VISUAL_STYLES[k][0] for k in self._t2v_style_keys]
        self.t2v_style_combo = ttk.Combobox(
            opt_row, values=self._t2v_style_labels,
            width=15, state='readonly', font=(UI_FONT, 8), style='Voice.TCombobox',
        )
        cur_style_idx = self._t2v_style_keys.index(self.t2v_visual_style.get()) if self.t2v_visual_style.get() in self._t2v_style_keys else 0
        self.t2v_style_combo.current(cur_style_idx)
        self.t2v_style_combo.pack(side='left', padx=(0, 8))
        self.t2v_style_combo.bind('<<ComboboxSelected>>', self._t2v_style_changed)

        self.t2v_script_btn = ModernButton(
            opt_row, text='✨ Đọc kịch bản & Chia cảnh', command=self.t2v_read_script,
            width=170, height=28, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'], border_color=THEME['cyan'],
        )
        self.t2v_script_btn.pack(side='right')

        sc_hint = Label(
            script_body,
            text='Đọc nhanh phụ đề YouTube (~3s) hoặc Whisper tự động → AI chia cảnh + mô tả nhân vật đồng nhất.',
            bg=THEME['card'], fg=THEME['dim'], font=(UI_FONT, 8), anchor='w', justify='left', wraplength=420,
        )
        sc_hint.pack(fill='x')
        sc_hint.bind('<Configure>', lambda e, l=sc_hint: l.configure(wraplength=max(1, e.width - 4)))

        # Top-Right Card: Official Video API Provider & Post-Production Config
        api_card, api_body = self._card(
            top_grid,
            'Tạo Video AI & Hậu kỳ Xuất MP4',
            'Dùng clip từ muse.ai / Google Flow (0đ) hoặc API chính thống + Lồng Việt & Phụ đề',
            pady=8,
        )
        api_card.grid(row=0, column=1, sticky='nsew', padx=(6, 0))

        prov_row = Frame(api_body, bg=THEME['card'])
        prov_row.pack(fill='x', pady=(0, 5))
        for idx, p_key in enumerate(T2V_PROVIDERS):
            prov_row.columnconfigure(idx, weight=1)
            btn = ModernButton(
                prov_row, text=T2V_PROVIDER_LABELS[p_key],
                command=lambda k=p_key: self._select_t2v_provider(k),
                width=92, height=25, radius=6, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 4, 0))
            self._t2v_provider_pills[p_key] = btn

        cred_row = Frame(api_body, bg=THEME['card'])
        cred_row.pack(fill='x', pady=(0, 5))
        Label(cred_row, text='Model', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 4))
        m_wrap, _ = self._styled_entry(cred_row, self.t2v_model)
        m_wrap.pack(side='left', fill='x', expand=True, padx=(0, 6))
        Label(cred_row, text='Key', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 4))
        k_wrap, self._t2v_key_entry = self._styled_entry(cred_row, self.t2v_api_key, show='•')
        k_wrap.pack(side='left', fill='x', expand=True)
        self._t2v_eye_btn = ModernButton(
            cred_row, text='Hiện', command=self._toggle_t2v_key_visibility,
            width=44, height=26, radius=6, font=(UI_FONT, 8), parent_bg=THEME['card'],
        )
        self._t2v_eye_btn.pack(side='left', padx=(4, 0))

        spec_row = Frame(api_body, bg=THEME['card'])
        spec_row.pack(fill='x', pady=(0, 4))
        Label(spec_row, text='Tỷ lệ', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 3))
        self.t2v_ratio_combo = ttk.Combobox(
            spec_row, textvariable=self.t2v_ratio, values=list(T2V_ASPECT_RATIOS),
            width=5, state='readonly', font=(UI_FONT, 8), style='Voice.TCombobox',
        )
        self.t2v_ratio_combo.pack(side='left', padx=(0, 5))
        self.t2v_ratio_combo.bind('<<ComboboxSelected>>', lambda e: self._t2v_persist_settings())

        Label(spec_row, text='Giây', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 3))
        self.t2v_dur_combo = ttk.Combobox(
            spec_row, textvariable=self.t2v_duration, values=[f'{d}s' for d in T2V_DURATIONS],
            width=4, state='readonly', font=(UI_FONT, 8), style='Voice.TCombobox',
        )
        self.t2v_dur_combo.pack(side='left', padx=(0, 5))
        self.t2v_dur_combo.bind('<<ComboboxSelected>>', lambda e: self._t2v_persist_settings())

        self.t2v_res_combo = ttk.Combobox(
            spec_row, textvariable=self.t2v_resolution, values=list(T2V_RESOLUTIONS),
            width=5, state='readonly', font=(UI_FONT, 8), style='Voice.TCombobox',
        )
        self.t2v_res_combo.pack(side='left', padx=(0, 5))
        self.t2v_res_combo.bind('<<ComboboxSelected>>', lambda e: self._t2v_persist_settings())

        out_wrap, _ = self._styled_entry(spec_row, self.t2v_output)
        out_wrap.pack(side='left', fill='x', expand=True)
        ModernButton(
            spec_row, text='Chọn', command=self._t2v_pick_output,
            width=44, height=26, radius=6, font=(UI_FONT, 8), parent_bg=THEME['card'],
        ).pack(side='left', padx=(4, 0))

        tog_row = Frame(api_body, bg=THEME['card'])
        tog_row.pack(fill='x')
        ToggleSwitch(tog_row, self.t2v_auto_merge, active_color=THEME['success'], parent_bg=THEME['card']).pack(side='left')
        Label(tog_row, text='Tự ghép', bg=THEME['card'], fg=THEME['text'], font=(UI_FONT, 8, 'bold')).pack(side='left', padx=(4, 8))
        ToggleSwitch(tog_row, self.t2v_add_narration, active_color=THEME['cyan'], parent_bg=THEME['card']).pack(side='left')
        Label(tog_row, text='Lồng Việt', bg=THEME['card'], fg=THEME['text'], font=(UI_FONT, 8, 'bold')).pack(side='left', padx=(4, 8))
        ToggleSwitch(tog_row, self.t2v_burn_sub, active_color=THEME['warning'], parent_bg=THEME['card']).pack(side='left')
        Label(tog_row, text='Phụ đề', bg=THEME['card'], fg=THEME['text'], font=(UI_FONT, 8, 'bold')).pack(side='left', padx=(4, 8))
        Label(tog_row, text='Âm gốc', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 3))
        self.t2v_vol_combo = ttk.Combobox(
            tog_row, textvariable=self.t2v_orig_vol, values=('0%', '15%', '25%', '40%', '60%', '100%'),
            width=5, state='readonly', font=(UI_FONT, 8), style='Voice.TCombobox',
        )
        self.t2v_vol_combo.pack(side='left')
        self.t2v_vol_combo.bind('<<ComboboxSelected>>', lambda e: self._t2v_persist_settings())

        # Middle Expanding Storyboard Card
        def _board_header_actions(bar):
            for label, cmd, w in (
                ('+ Thêm', self.t2v_add_empty_card, 58),
                ('Nạp .txt', self.t2v_import_txt, 60),
                ('Xuất .txt', self.t2v_export_txt, 62),
                ('Mẫu .txt', self.t2v_download_sample, 60),
                ('Lưu DA', self.t2v_save_project, 56),
                ('Mở DA', self.t2v_load_project, 54),
                ('Xóa hết', self.t2v_clear_all, 56),
            ):
                ModernButton(
                    bar, text=label, command=cmd,
                    width=w, height=25, radius=6, font=(UI_FONT, 8), parent_bg=THEME['card'],
                ).pack(side='left', padx=(4, 0))

        board_card, board_body = self._card(
            parent,
            'Bảng kịch bản nhiều cảnh (Storyboard)',
            right_builder=_board_header_actions,
            pady=7,
        )
        board_card.grid(row=1, column=0, sticky='nsew')

        # Storyboard Action Toolbar (Muse.ai / Flow 0đ bridge + Post-production + API)
        tb = Frame(board_body, bg=THEME['card'])
        tb.pack(fill='x', pady=(0, 6))
        self.t2v_merge_btn = ModernButton(
            tb, text='🎬 Ghép & Xuất MP4', command=self.t2v_merge_now,
            bg_color=THEME['success_soft'], hover_color='#065F46', fg_color='#6EE7B7', border_color='#047857',
            width=140, height=30, radius=8, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['card'],
        )
        self.t2v_merge_btn.pack(side='left', padx=(0, 5))
        self.t2v_run_btn = ModernButton(
            tb, text='▶ Tạo API (0)', command=self.t2v_run_all,
            bg_color=THEME['accent'], hover_color=THEME['accent_hover'], fg_color='#FFFFFF',
            width=112, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
        )
        self.t2v_run_btn.pack(side='left', padx=(0, 5))
        self.t2v_stop_btn = ModernButton(
            tb, text='■ Dừng', command=self.t2v_cancel, state='disabled',
            bg_color=THEME['danger'], hover_color=THEME['danger_hover'], fg_color='#FFFFFF',
            width=64, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
        )
        self.t2v_stop_btn.pack(side='left', padx=(0, 8))

        self.t2v_import_clips_btn = ModernButton(
            tb, text='📥 Nạp clip', command=self.t2v_import_clips,
            bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'], border_color=THEME['cyan'],
            width=92, height=28, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
        )
        self.t2v_import_clips_btn.pack(side='left', padx=(0, 4))
        ModernButton(
            tb, text='📋 Prompt sạch', command=self.t2v_export_clean_prompts,
            width=102, height=28, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            border_color=THEME['input_border'],
        ).pack(side='left', padx=(0, 4))
        ModernButton(
            tb, text='🌐 Mở muse.ai', command=lambda: self._t2v_open_web_site('https://muse.ai', 'muse.ai'),
            width=100, height=28, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color='#1E1B4B', hover_color='#312E81', fg_color='#C4B5FD', border_color='#4C1D95',
        ).pack(side='left', padx=(0, 4))
        ModernButton(
            tb, text='🌐 Flow', command=lambda: self._t2v_open_web_site('https://labs.google/fx/tools/flow', 'Google Flow'),
            width=64, height=28, radius=7, font=(UI_FONT, 8), parent_bg=THEME['card'],
            border_color=THEME['input_border'],
        ).pack(side='left', padx=(0, 4))
        ModernButton(
            tb, text='📖 Hướng dẫn', command=self.t2v_show_guide,
            width=94, height=28, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color='#1C1917', hover_color='#292524', fg_color='#FCD34D', border_color='#78350F',
        ).pack(side='right')

        # Consistency Row: Prefix + [CHARACTERS Description]
        cons_row = Frame(board_body, bg=THEME['card'])
        cons_row.pack(fill='x', pady=(0, 6))
        cons_row.columnconfigure(0, weight=2)
        cons_row.columnconfigure(1, weight=3)

        p_col = Frame(cons_row, bg=THEME['card'])
        p_col.grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        Label(p_col, text='Tiền tố chung (Prefix — tự ghép vào đầu mọi cảnh)', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(anchor='w', pady=(0, 2))
        pref_wrap, _ = self._styled_entry(p_col, self.t2v_prefix)
        pref_wrap.pack(fill='x')

        c_col = Frame(cons_row, bg=THEME['card'])
        c_col.grid(row=0, column=1, sticky='nsew')
        Label(c_col, text='Mô tả nhân vật cố định ([CHARACTERS Description])', bg=THEME['card'], fg=THEME['cyan'], font=(UI_FONT, 8, 'bold')).pack(anchor='w', pady=(0, 2))
        c_wrap = Frame(c_col, bg=THEME['input_border'], padx=1, pady=1)
        c_wrap.pack(fill='x')
        self.t2v_chars_text = Text(
            c_wrap, height=2, wrap='word', font=(UI_FONT, 8),
            bg=THEME['input_bg'], fg=THEME['text'], insertbackground=THEME['cyan'],
            relief='flat', bd=0, padx=7, pady=3, highlightthickness=0,
        )
        self.t2v_chars_text.pack(fill='x')

        # Scrollable Cards Canvas
        cards_outer = Frame(board_body, bg=THEME['border'], padx=1, pady=1)
        cards_outer.pack(fill='both', expand=True, pady=(0, 6))
        cards_box = Frame(cards_outer, bg=THEME['bg'])
        cards_box.pack(fill='both', expand=True)
        self.t2v_cards_canvas = canvas = Canvas(cards_box, bg=THEME['bg'], bd=0, highlightthickness=0, height=180)
        c_bar = ttk.Scrollbar(cards_box, orient='vertical', command=canvas.yview, style='Dark.Vertical.TScrollbar')
        canvas.configure(yscrollcommand=c_bar.set, yscrollincrement=20)
        c_bar.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)

        self.t2v_cards_inner = inner = Frame(canvas, bg=THEME['bg'], padx=8, pady=8)
        win_id = canvas.create_window(0, 0, anchor='nw', window=inner)
        inner.bind('<Configure>', lambda e: canvas.configure(scrollregion=canvas.bbox('all')))
        canvas.bind('<Configure>', lambda e: canvas.itemconfigure(win_id, width=e.width))

        def _t2v_scroll(event):
            if self._active_tab != 't2v':
                return
            w_str = str(event.widget)
            if event.widget in (canvas, inner) or w_str.startswith(str(inner) + '.'):
                if canvas.yview() != (0.0, 1.0):
                    canvas.yview_scroll(-2 if event.delta > 0 else 2, 'units')

        self.bind('<MouseWheel>', _t2v_scroll, add='+')

        # Bottom compact status + progress + mini log
        bot = Frame(board_body, bg=THEME['card'])
        bot.pack(fill='x')
        st_row = Frame(bot, bg=THEME['card'])
        st_row.pack(fill='x', pady=(0, 3))
        Label(st_row, textvariable=self.t2v_status_var, bg=THEME['card'], fg=THEME['text'], font=(UI_FONT, 8, 'bold')).pack(side='left')
        Label(st_row, textvariable=self.t2v_pct_var, bg=THEME['card'], fg=THEME['cyan'], font=(UI_FONT, 9, 'bold')).pack(side='right')
        RoundedProgressBar(bot, self.t2v_progress, height=8, parent_bg=THEME['card']).pack(fill='x', pady=(0, 5))

        log_wrap = Frame(bot, bg=THEME['border'], padx=1, pady=1)
        log_wrap.pack(fill='x')
        log_in = Frame(log_wrap, bg=THEME['input_bg'])
        log_in.pack(fill='x')
        self.t2v_log = Text(
            log_in, height=3, wrap='word', font=(MONO_FONT, 8),
            bg=THEME['input_bg'], fg='#CBD5E1', state='disabled',
            relief='flat', bd=0, padx=8, pady=4, highlightthickness=0,
        )
        t2v_lbar = ttk.Scrollbar(log_in, command=self.t2v_log.yview, style='Dark.Vertical.TScrollbar')
        self.t2v_log.configure(yscrollcommand=t2v_lbar.set)
        t2v_lbar.pack(side='right', fill='y')
        self.t2v_log.pack(side='left', fill='both', expand=True)

        self._t2v_render_cards()

    def _emit_t2v(self, kind: str, payload):
        with self._t2v_lock:
            self._t2v_queue.append((kind, payload))

    def _drain_t2v_events(self):
        with self._t2v_lock:
            if not self._t2v_queue:
                return
            items = list(self._t2v_queue)
            self._t2v_queue.clear()
        for kind, payload in items:
            if kind == 'log':
                self._t2v_append_log(payload)
            elif kind == 'status':
                self.t2v_status_var.set(str(payload))
            elif kind == 'progress':
                self.t2v_progress.set(float(payload))
            elif kind == 'scene_update':
                idx, status, video_path, error = payload
                self._t2v_update_card_status(idx, status, video_path, error)
            elif kind == 'script_ready':
                title, characters, scenes = payload
                self._t2v_source_title = title
                self._t2v_set_characters(characters)
                self._t2v_scenes = list(scenes)
                self._t2v_last_merged = None
                self._t2v_last_dir = None
                self._t2v_render_cards()
                self.t2v_status_var.set(f'Đã chia xong {len(scenes)} cảnh từ "{title[:60]}" — Bấm 📋 Copy dán sang muse.ai hoặc ▶ Tạo API!')
                self.t2v_progress.set(100.0)
            elif kind == 'merged':
                self._t2v_last_merged = Path(payload)
                self._t2v_last_dir = self._t2v_last_merged.parent
            elif kind == 'run_dir':
                self._t2v_last_dir = Path(payload)
            elif kind == 'done':
                ok_msg, err_msg = payload
                self._t2v_set_busy(False)
                if err_msg:
                    self.t2v_status_var.set(f'Lỗi: {err_msg[:120]}')
                    self._t2v_append_log(f'Lỗi: {err_msg}')
                    messagebox.showerror('Text → Video AI', err_msg)
                elif ok_msg:
                    self.t2v_status_var.set(ok_msg)
                    self._t2v_append_log(ok_msg)

    def _t2v_append_log(self, text: str):
        if not hasattr(self, 't2v_log'):
            return
        self.t2v_log.configure(state='normal')
        try:
            self.t2v_log.insert(END, str(text).rstrip() + '\n')
            self.t2v_log.delete('1.0', 'end - 400 lines')
            self.t2v_log.see(END)
        finally:
            self.t2v_log.configure(state='disabled')

    def _sync_t2v_progress_label(self):
        try:
            pct = max(0.0, min(100.0, float(self.t2v_progress.get())))
            self.t2v_pct_var.set(f'{pct:.0f}%')
        except (TclError, ValueError, TypeError):
            pass

    def _t2v_style_changed(self, _=None):
        idx = self.t2v_style_combo.current()
        if 0 <= idx < len(self._t2v_style_keys):
            self.t2v_visual_style.set(self._t2v_style_keys[idx])
        self._t2v_persist_settings()

    def _t2v_stash_provider(self):
        prov = getattr(self, '_t2v_active_provider', 'gemini_omni')
        cfgs = getattr(self, '_t2v_provider_configs', None)
        if isinstance(cfgs, dict) and prov in cfgs:
            cfgs[prov] = {
                'model': self.t2v_model.get().strip(),
                'api_key': self.t2v_api_key.get().strip(),
            }

    def _t2v_duration_int(self) -> int:
        raw = self.t2v_duration.get().strip().rstrip('sS')
        try:
            return max(3, min(30, int(raw)))
        except ValueError:
            return 8

    def _t2v_orig_vol_float(self) -> float:
        raw = self.t2v_orig_vol.get().strip().rstrip('%') if hasattr(self, 't2v_orig_vol') else '25'
        try:
            return max(0.0, min(1.0, float(raw) / 100.0))
        except ValueError:
            return 0.25

    def _t2v_persist_settings(self):
        try:
            self._t2v_stash_provider()
            save_t2v_settings({
                'provider': self._t2v_active_provider,
                'aspect_ratio': self.t2v_ratio.get() if self.t2v_ratio.get() in T2V_ASPECT_RATIOS else '16:9',
                'duration': self._t2v_duration_int(),
                'resolution': self.t2v_resolution.get() if self.t2v_resolution.get() in T2V_RESOLUTIONS else '720p',
                'visual_style': self.t2v_visual_style.get() if self.t2v_visual_style.get() in T2V_VISUAL_STYLES else 'cinematic',
                'scene_count': self.t2v_scene_count.get() or 'Tự động',
                'prefix': self.t2v_prefix.get().strip(),
                'auto_merge': bool(self.t2v_auto_merge.get()),
                'add_narration': bool(self.t2v_add_narration.get()),
                'burn_subtitles': bool(self.t2v_burn_sub.get()) if hasattr(self, 't2v_burn_sub') else True,
                'orig_audio_vol': self._t2v_orig_vol_float(),
                'output': self.t2v_output.get().strip(),
                'providers': {k: dict(v) for k, v in self._t2v_provider_configs.items()},
            })
        except (OSError, TclError, ValueError, TypeError):
            pass

    def _select_t2v_provider(self, provider: str):
        if provider not in T2V_PROVIDERS or self._t2v_busy:
            return
        self._t2v_stash_provider()
        self._t2v_active_provider = provider
        self.t2v_provider.set(provider)
        saved = self._t2v_provider_configs.get(provider, T2V_PROVIDER_DEFAULTS[provider])
        self.t2v_model.set(saved.get('model') or T2V_PROVIDER_DEFAULTS[provider]['model'])
        self.t2v_api_key.set(saved.get('api_key', ''))
        self._sync_t2v_provider_ui()
        self._t2v_persist_settings()

    def _sync_t2v_provider_ui(self):
        prov = self._t2v_active_provider
        for key, btn in self._t2v_provider_pills.items():
            if key == prov:
                color = THEME['success'] if key == 'pollinations' else THEME['cyan']
                bg = THEME['success_soft'] if key == 'pollinations' else THEME['accent_soft']
                btn.configure(bg_color=bg, hover_color=bg, fg_color=color, border_color=color)
            else:
                btn.configure(
                    bg_color=THEME['input_bg'], hover_color=THEME['btn'],
                    fg_color=THEME['muted'], border_color=THEME['input_border'],
                )
        hints = {
            'gemini_omni': 'Bỏ trống Key sẽ dùng chung Gemini Key ở Tab 1 (có âm thanh gốc)',
            'fal': 'Nhập fal.ai Key (hỗ trợ Kling, Wan, Hailuo, Seedance...)',
            'gemini_storyboard': 'Bỏ trống Key sẽ dùng chung Gemini Key ở Tab 1 (Ảnh AI → Ken Burns)',
            'pollinations': 'Miễn phí không cần Key! (Nhập key pollinations.ai nếu chạy nhiều cảnh)',
        }
        self._t2v_hint_var.set(hints.get(prov, ''))

    def _toggle_t2v_key_visibility(self):
        self._t2v_show_key = not self._t2v_show_key
        self._t2v_key_entry.configure(show='' if self._t2v_show_key else '•')
        self._t2v_eye_btn.configure(text='Ẩn' if self._t2v_show_key else 'Hiện')

    def _t2v_paste_url(self):
        try:
            clip = self.clipboard_get().strip()
        except TclError:
            return
        if clip:
            self.t2v_source_url.set(extract_source(clip) or clip)

    def _t2v_pick_source_file(self):
        path = filedialog.askopenfilename(filetypes=[('Video', '*.mp4 *.mkv *.mov *.avi *.webm *.m4v'), ('Tất cả', '*.*')])
        if path:
            self.t2v_source_url.set(path)

    def _t2v_pick_output(self):
        path = filedialog.askdirectory()
        if path:
            self.t2v_output.set(path)
            self._t2v_persist_settings()

    def _t2v_open_web_site(self, url: str, label: str):
        try:
            webbrowser.open(url)
            self.t2v_status_var.set(f'Đã mở {label} trên trình duyệt — bấm "📋 Copy" ở từng cảnh để dán prompt!')
            self._t2v_append_log(f'Mở trình duyệt: {url}')
        except Exception as exc:
            messagebox.showerror('Mở trình duyệt', f'Không mở được {url}: {exc}')

    def t2v_show_guide(self):
        guide_text = T2V_GUIDE_TEXT
        for cand in (
            Path(__file__).resolve().parent / 'HUONG_DAN_TEXT_TO_VIDEO.md',
            Path(__file__).resolve().parent.parent / 'HUONG_DAN_TEXT_TO_VIDEO.md',
        ):
            if cand.is_file():
                try:
                    guide_text = cand.read_text(encoding='utf-8')
                    break
                except OSError:
                    pass
        win = Toplevel(self)
        win.title('Hướng dẫn sử dụng — Text → Video AI (DoRa Studio)')
        win.geometry('780x580')
        win.minsize(600, 420)
        win.configure(bg=THEME['bg'])
        _enable_windows_polish(win)

        outer = Frame(win, bg=THEME['bg'], padx=14, pady=12)
        outer.pack(fill='both', expand=True)
        Label(
            outer, text='📖 Hướng dẫn quy trình 0đ: YouTube → muse.ai / Google Flow → DoRa Studio',
            bg=THEME['bg'], fg=THEME['cyan'], font=(UI_FONT, 11, 'bold'),
        ).pack(anchor='w', pady=(0, 8))
        box_wrap = Frame(outer, bg=THEME['border'], padx=1, pady=1)
        box_wrap.pack(fill='both', expand=True, pady=(0, 10))
        box_in = Frame(box_wrap, bg=THEME['input_bg'])
        box_in.pack(fill='both', expand=True)
        txt = Text(
            box_in, wrap='word', font=(UI_FONT, 9),
            bg=THEME['input_bg'], fg=THEME['text'], relief='flat', bd=0,
            padx=12, pady=10, highlightthickness=0,
        )
        bar = ttk.Scrollbar(box_in, command=txt.yview, style='Dark.Vertical.TScrollbar')
        txt.configure(yscrollcommand=bar.set)
        bar.pack(side='right', fill='y')
        txt.pack(side='left', fill='both', expand=True)
        txt.insert('1.0', guide_text)
        txt.configure(state='disabled')

        btns = Frame(outer, bg=THEME['bg'])
        btns.pack(fill='x')
        ModernButton(
            btns, text='🌐 Mở muse.ai', command=lambda: self._t2v_open_web_site('https://muse.ai', 'muse.ai'),
            width=116, height=32, radius=8, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['bg'],
            bg_color='#1E1B4B', hover_color='#312E81', fg_color='#C4B5FD',
        ).pack(side='left')
        ModernButton(
            btns, text='Đóng', command=win.destroy,
            width=86, height=32, radius=8, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['bg'],
            bg_color=THEME['accent'], hover_color=THEME['accent_hover'], fg_color='#FFFFFF',
        ).pack(side='right')
        win.transient(self)
        win.lift()

    def _t2v_get_characters(self) -> str:
        return self.t2v_chars_text.get('1.0', END).strip() if hasattr(self, 't2v_chars_text') else ''

    def _t2v_set_characters(self, text: str):
        if hasattr(self, 't2v_chars_text'):
            self.t2v_chars_text.delete('1.0', END)
            if text:
                self.t2v_chars_text.insert('1.0', text.strip())

    def _t2v_sync_cards_from_widgets(self):
        for idx, info in enumerate(self._t2v_card_widgets):
            if idx >= len(self._t2v_scenes):
                break
            sc = self._t2v_scenes[idx]
            try:
                sc.title = info['title_var'].get().strip()
                sc.prompt = info['prompt_text'].get('1.0', END).strip()
                sc.narration = info['narr_var'].get().strip()
            except TclError:
                pass

    def _t2v_update_run_label(self):
        ready_cnt = sum(1 for s in self._t2v_scenes if s.video_path and Path(s.video_path).is_file())
        if hasattr(self, 't2v_run_btn'):
            self.t2v_run_btn.configure(text=f'▶ Tạo API ({len(self._t2v_scenes)})')
        if hasattr(self, 't2v_merge_btn'):
            suffix = f' ({ready_cnt}/{len(self._t2v_scenes)})' if self._t2v_scenes else ''
            self.t2v_merge_btn.configure(text=f'🎬 Ghép MP4{suffix}')

    def _t2v_render_cards(self):
        if not hasattr(self, 't2v_cards_inner'):
            return
        for child in self.t2v_cards_inner.winfo_children():
            child.destroy()
        self._t2v_card_widgets = []
        self._t2v_update_run_label()

        if not self._t2v_scenes:
            empty = Frame(self.t2v_cards_inner, bg=THEME['bg'], pady=28)
            empty.pack(fill='x')
            Label(
                empty,
                text='Chưa có cảnh nào trong bảng kịch bản',
                bg=THEME['bg'], fg=THEME['muted'], font=(UI_FONT, 11, 'bold'),
            ).pack()
            Label(
                empty,
                text='Luồng 0đ chuẩn: ① Dán link YouTube → "✨ Đọc kịch bản & Chia cảnh"  →  ② "📋 Copy" dán sang muse.ai / Google Flow  →  ③ "📥 Nạp clip"  →  ④ "🎬 Ghép MP4"!',
                bg=THEME['bg'], fg=THEME['dim'], font=(UI_FONT, 8), wraplength=760, justify='center',
            ).pack(pady=(5, 0))
            return

        for idx, card in enumerate(self._t2v_scenes):
            border_c = THEME['success'] if card.status.startswith('✓') else (
                THEME['danger'] if card.status.startswith('✕') else (
                    THEME['cyan'] if 'Đang' in card.status else THEME['input_border']
                )
            )
            outer = Frame(self.t2v_cards_inner, bg=border_c, padx=1, pady=1)
            outer.pack(fill='x', pady=(0, 8))
            inner = Frame(outer, bg=THEME['card_alt'], padx=10, pady=7)
            inner.pack(fill='x')

            # Card header row
            hdr = Frame(inner, bg=THEME['card_alt'])
            hdr.pack(fill='x', pady=(0, 5))
            Label(hdr, text=f'#{idx + 1}', bg=THEME['accent_soft'], fg=THEME['cyan'],
                  font=(UI_FONT, 8, 'bold'), padx=6, pady=2).pack(side='left', padx=(0, 6))

            title_var = StringVar(value=card.title or f'SCENE {idx + 1}')
            t_wrap = Frame(hdr, bg=THEME['input_border'], padx=1, pady=1)
            t_wrap.pack(side='left', fill='x', expand=True, padx=(0, 6))
            Entry(
                t_wrap, textvariable=title_var, bg=THEME['input_bg'], fg=THEME['text'],
                insertbackground=THEME['cyan'], relief='flat', bd=0, font=(UI_FONT, 9, 'bold'),
                highlightthickness=0,
            ).pack(fill='x', padx=6, pady=2)

            st_fg = '#6EE7B7' if card.status.startswith('✓') else (
                '#FCA5A5' if card.status.startswith('✕') else (
                    THEME['cyan'] if 'Đang' in card.status else THEME['muted']
                )
            )
            st_lbl = Label(hdr, text=card.status, bg=THEME['card_alt'], fg=st_fg, font=(UI_FONT, 8, 'bold'))
            st_lbl.pack(side='left', padx=(0, 6))

            has_vid = bool(card.video_path and Path(card.video_path).is_file())
            ModernButton(
                hdr, text='×', command=lambda i=idx: self._t2v_delete_card(i),
                width=22, height=24, radius=6, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['card_alt'],
            ).pack(side='right', padx=(2, 0))
            play_btn = ModernButton(
                hdr, text='▶ Xem', command=lambda i=idx: self._t2v_play_card(i),
                state='normal' if has_vid else 'disabled',
                width=48, height=24, radius=6, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card_alt'],
                bg_color=THEME['success_soft'], hover_color='#065F46', fg_color='#6EE7B7',
            )
            play_btn.pack(side='right', padx=(2, 0))
            gen_btn = ModernButton(
                hdr, text='▶ API', command=lambda i=idx: self._t2v_run_single(i),
                state='disabled' if self._t2v_busy else 'normal',
                width=46, height=24, radius=6, font=(UI_FONT, 8), parent_bg=THEME['card_alt'],
            )
            gen_btn.pack(side='right', padx=(2, 0))
            clip_btn = ModernButton(
                hdr, text='📂 Clip', command=lambda i=idx: self._t2v_pick_card_clip(i),
                state='disabled' if self._t2v_busy else 'normal',
                width=54, height=24, radius=6, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card_alt'],
                bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'],
            )
            clip_btn.pack(side='right', padx=(2, 0))
            ModernButton(
                hdr, text='📋 Copy', command=lambda i=idx: self._t2v_copy_card_prompt(i),
                width=58, height=24, radius=6, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card_alt'],
                bg_color='#1E1B4B', hover_color='#312E81', fg_color='#C4B5FD',
            ).pack(side='right', padx=(2, 0))
            ModernButton(
                hdr, text='↓', command=lambda i=idx: self._t2v_move_card(i, 1),
                state='normal' if idx < len(self._t2v_scenes) - 1 else 'disabled',
                width=22, height=24, radius=6, font=(UI_FONT, 8), parent_bg=THEME['card_alt'],
            ).pack(side='right', padx=(2, 0))
            ModernButton(
                hdr, text='↑', command=lambda i=idx: self._t2v_move_card(i, -1),
                state='normal' if idx > 0 else 'disabled',
                width=22, height=24, radius=6, font=(UI_FONT, 8), parent_bg=THEME['card_alt'],
            ).pack(side='right')

            # Prompt Text
            p_wrap = Frame(inner, bg=THEME['input_border'], padx=1, pady=1)
            p_wrap.pack(fill='x', pady=(0, 4))
            prompt_box = Text(
                p_wrap, height=3, wrap='word', font=(UI_FONT, 9),
                bg=THEME['input_bg'], fg=THEME['text'], insertbackground=THEME['cyan'],
                relief='flat', bd=0, padx=7, pady=4, highlightthickness=0,
            )
            prompt_box.insert('1.0', card.prompt)
            prompt_box.pack(fill='x')

            # Vietnamese Narration row
            n_row = Frame(inner, bg=THEME['card_alt'])
            n_row.pack(fill='x')
            Label(n_row, text='Lời dẫn Việt (TTS & Phụ đề):', bg=THEME['card_alt'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 6))
            narr_var = StringVar(value=card.narration)
            n_wrap = Frame(n_row, bg=THEME['input_border'], padx=1, pady=1)
            n_wrap.pack(side='left', fill='x', expand=True)
            Entry(
                n_wrap, textvariable=narr_var, bg=THEME['input_bg'], fg='#E2E8F0',
                insertbackground=THEME['cyan'], relief='flat', bd=0, font=(UI_FONT, 8),
                highlightthickness=0,
            ).pack(fill='x', padx=6, pady=2)

            err_lbl = Label(
                inner, text=card.error, bg=THEME['card_alt'], fg='#FCA5A5',
                font=(UI_FONT, 8), anchor='w', justify='left', wraplength=820,
            )
            if card.error:
                err_lbl.pack(fill='x', pady=(3, 0))

            self._t2v_card_widgets.append({
                'outer': outer, 'title_var': title_var, 'prompt_text': prompt_box,
                'narr_var': narr_var, 'status_lbl': st_lbl, 'err_lbl': err_lbl,
                'play_btn': play_btn, 'gen_btn': gen_btn, 'clip_btn': clip_btn,
            })

    def _t2v_update_card_status(self, idx: int, status: str, video_path: str, error: str):
        if not (0 <= idx < len(self._t2v_scenes)):
            return
        card = self._t2v_scenes[idx]
        card.status = status
        if video_path:
            card.video_path = video_path
        card.error = error
        self._t2v_update_run_label()
        if idx >= len(self._t2v_card_widgets):
            return
        w = self._t2v_card_widgets[idx]
        border_c = THEME['success'] if status.startswith('✓') else (
            THEME['danger'] if status.startswith('✕') else (
                THEME['cyan'] if 'Đang' in status else THEME['input_border']
            )
        )
        st_fg = '#6EE7B7' if status.startswith('✓') else (
            '#FCA5A5' if status.startswith('✕') else (
                THEME['cyan'] if 'Đang' in status else THEME['muted']
            )
        )
        try:
            w['outer'].configure(bg=border_c)
            w['status_lbl'].configure(text=status, fg=st_fg)
            w['play_btn'].configure(state='normal' if (card.video_path and Path(card.video_path).is_file()) else 'disabled')
            if error:
                w['err_lbl'].configure(text=error)
                if not w['err_lbl'].winfo_ismapped():
                    w['err_lbl'].pack(fill='x', pady=(3, 0))
            elif w['err_lbl'].winfo_ismapped():
                w['err_lbl'].pack_forget()
        except TclError:
            pass

    def _t2v_set_busy(self, busy: bool):
        self._t2v_busy = busy
        state = 'disabled' if busy else 'normal'
        for name in ('t2v_run_btn', 't2v_merge_btn', 't2v_script_btn', 't2v_import_clips_btn'):
            if hasattr(self, name):
                getattr(self, name).configure(state=state)
        if hasattr(self, 't2v_stop_btn'):
            self.t2v_stop_btn.configure(state='normal' if busy else 'disabled')
        if hasattr(self, 'updatebtn') and not self._busy:
            self.updatebtn.configure(state=state)
        for w in self._t2v_card_widgets:
            try:
                w['gen_btn'].configure(state=state)
                if 'clip_btn' in w:
                    w['clip_btn'].configure(state=state)
            except TclError:
                pass

    def _t2v_copy_card_prompt(self, idx: int) -> str:
        self._t2v_sync_cards_from_widgets()
        if not (0 <= idx < len(self._t2v_scenes)):
            return ''
        card = self._t2v_scenes[idx]
        text = format_scene_prompt_for_web(
            card,
            characters=self._t2v_get_characters(),
            prefix=self.t2v_prefix.get().strip(),
            aspect_ratio=self.t2v_ratio.get(),
            duration=self._t2v_duration_int(),
        )
        if not text:
            messagebox.showwarning('Copy prompt', f'Cảnh #{idx + 1} chưa có nội dung prompt.')
            return ''
        try:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.update_idletasks()
        except TclError:
            pass
        self.t2v_status_var.set(f'✓ Đã copy prompt sạch Cảnh #{idx + 1} (không dính VOICE) — dán vào muse.ai / Google Flow!')
        self._t2v_append_log(f'📋 Đã copy prompt sạch Cảnh #{idx + 1} ({len(text)} ký tự).')
        return text

    def _t2v_pick_card_clip(self, idx: int, path: str | Path | None = None):
        if self._t2v_busy or not (0 <= idx < len(self._t2v_scenes)):
            return
        self._t2v_sync_cards_from_widgets()
        if path is None:
            path = filedialog.askopenfilename(
                title=f'Chọn clip video cho Cảnh #{idx + 1}',
                filetypes=[('Video', '*.mp4 *.mov *.mkv *.webm *.m4v *.avi'), ('Tất cả', '*.*')],
            )
        if not path:
            return
        clip = Path(path)
        if not clip.is_file() or clip.stat().st_size == 0:
            messagebox.showerror('Nạp clip', f'Tệp video không hợp lệ hoặc bị rỗng (0 KB): {clip.name}')
            return
        short_name = clip.name if len(clip.name) <= 18 else (clip.name[:15] + '…')
        self._t2v_update_card_status(idx, f'✓ {short_name}', str(clip.resolve()), '')
        self.t2v_status_var.set(f'Đã nạp clip "{clip.name}" vào Cảnh #{idx + 1} — sẵn sàng ghép MP4!')
        self._t2v_append_log(f'📂 Cảnh #{idx + 1} ← {clip}')

    def t2v_import_clips(self, paths: Path | list[Path] | tuple[Path, ...] | None = None):
        """Batch import downloaded video clips from muse.ai / Google Flow / PixVerse and auto-assign to scenes."""
        if self._t2v_busy:
            return
        self._t2v_sync_cards_from_widgets()
        if paths is None:
            chosen = filedialog.askopenfilenames(
                title='Chọn các clip MP4 đã tải từ muse.ai / Google Flow (Ctrl+A chọn tất cả)',
                filetypes=[('Video', '*.mp4 *.mov *.mkv *.webm *.m4v *.avi'), ('Tất cả', '*.*')],
            )
            if not chosen:
                return
            source_input: Path | list[Path] = [Path(p) for p in chosen]
        else:
            source_input = paths

        assignments, extra, ordered = match_clips_to_scenes(source_input, scene_count=len(self._t2v_scenes))
        if not ordered:
            messagebox.showwarning('Nạp clip', 'Không tìm thấy tệp video hợp lệ nào (.mp4, .mov, .mkv, .webm).')
            return

        if not self._t2v_scenes:
            # No scenes yet -> create cards automatically for every imported clip
            for i, clip in enumerate(ordered, 1):
                short_name = clip.name if len(clip.name) <= 18 else (clip.name[:15] + '…')
                self._t2v_scenes.append(SceneCard(
                    title=f'SCENE {i}: {clip.stem}',
                    prompt='',
                    narration='',
                    duration=self._t2v_duration_int(),
                    status=f'✓ {short_name}',
                    video_path=str(clip.resolve()),
                ))
            self._t2v_last_dir = None
            self._t2v_last_merged = None
            self._t2v_render_cards()
            self.t2v_status_var.set(f'Đã tạo {len(ordered)} cảnh từ các clip đã nạp — nhập lời dẫn Việt rồi bấm 🎬 Ghép MP4!')
            self._t2v_append_log(f'📥 Đã nạp {len(ordered)} clip mới vào bảng kịch bản.')
            return

        for idx, clip in assignments.items():
            short_name = clip.name if len(clip.name) <= 18 else (clip.name[:15] + '…')
            card = self._t2v_scenes[idx]
            card.video_path = str(clip.resolve())
            card.status = f'✓ {short_name}'
            card.error = ''

        if extra:
            add_extra = messagebox.askyesno(
                'Có thêm clip dư',
                f'Đã nạp {len(assignments)}/{len(self._t2v_scenes)} cảnh hiện có.\n'
                f'Còn dư {len(extra)} clip nữa — bạn có muốn tự thêm {len(extra)} cảnh mới vào cuối bảng không?',
            )
            if add_extra:
                for clip in extra:
                    short_name = clip.name if len(clip.name) <= 18 else (clip.name[:15] + '…')
                    self._t2v_scenes.append(SceneCard(
                        title=f'SCENE {len(self._t2v_scenes) + 1}: {clip.stem}',
                        prompt='',
                        narration='',
                        duration=self._t2v_duration_int(),
                        status=f'✓ {short_name}',
                        video_path=str(clip.resolve()),
                    ))

        self._t2v_last_dir = None
        self._t2v_last_merged = None
        self._t2v_render_cards()
        ready_cnt = sum(1 for s in self._t2v_scenes if s.video_path and Path(s.video_path).is_file())
        self.t2v_status_var.set(f'Đã nạp xong {len(assignments)} clip ({ready_cnt}/{len(self._t2v_scenes)} cảnh sẵn sàng) — bấm 🎬 Ghép & Xuất MP4!')
        self._t2v_append_log(f'📥 Đã khớp {len(assignments)} clip vào bảng ({ready_cnt}/{len(self._t2v_scenes)} cảnh có clip).')

    def t2v_export_clean_prompts(self, path: str | Path | None = None) -> str:
        """Export clean English visual prompts ONLY (no VOICE lines) for muse.ai / Google Flow / Tool Muse."""
        self._t2v_sync_cards_from_widgets()
        if not self._t2v_scenes:
            messagebox.showinfo('Prompt sạch', 'Chưa có cảnh nào trong bảng để xuất.')
            return ''
        content = export_clean_prompts_txt(
            self._t2v_get_characters(),
            self._t2v_scenes,
            prefix=self.t2v_prefix.get().strip(),
        )
        if path is None:
            path = filedialog.asksaveasfilename(
                initialfile='DoRa_Prompt_Sach_Muse.txt',
                defaultextension='.txt',
                filetypes=[('Prompt Text', '*.txt')],
            )
        if not path:
            return ''
        try:
            Path(path).write_text(content, encoding='utf-8')
            try:
                self.clipboard_clear()
                self.clipboard_append(content)
                self.update_idletasks()
            except TclError:
                pass
            self.t2v_status_var.set(f'✓ Đã xuất prompt sạch (không dính VOICE) → {Path(path).name} & copy vào clipboard!')
            self._t2v_append_log(f'📋 Đã xuất file prompt sạch → {path}')
            return content
        except Exception as exc:
            messagebox.showerror('Prompt sạch', str(exc))
            return ''

    def t2v_add_empty_card(self):
        if self._t2v_busy:
            return
        self._t2v_sync_cards_from_widgets()
        idx = len(self._t2v_scenes) + 1
        self._t2v_scenes.append(SceneCard(title=f'SCENE {idx}', prompt='', narration='', duration=self._t2v_duration_int()))
        self._t2v_render_cards()

    def _t2v_delete_card(self, idx: int):
        if self._t2v_busy or not (0 <= idx < len(self._t2v_scenes)):
            return
        self._t2v_sync_cards_from_widgets()
        self._t2v_scenes.pop(idx)
        self._t2v_render_cards()

    def _t2v_move_card(self, idx: int, delta: int):
        if self._t2v_busy:
            return
        target = idx + delta
        if not (0 <= idx < len(self._t2v_scenes) and 0 <= target < len(self._t2v_scenes)):
            return
        self._t2v_sync_cards_from_widgets()
        self._t2v_scenes[idx], self._t2v_scenes[target] = self._t2v_scenes[target], self._t2v_scenes[idx]
        self._t2v_render_cards()

    def _t2v_play_card(self, idx: int):
        if 0 <= idx < len(self._t2v_scenes):
            vp = self._t2v_scenes[idx].video_path
            if vp and Path(vp).is_file():
                try:
                    open_path(Path(vp))
                except Exception as exc:
                    messagebox.showerror('Xem cảnh', str(exc))

    def t2v_clear_all(self):
        if self._t2v_busy or not self._t2v_scenes:
            return
        if messagebox.askyesno('Xóa bảng kịch bản', f'Xóa toàn bộ {len(self._t2v_scenes)} cảnh hiện tại?'):
            self._t2v_scenes = []
            self._t2v_last_merged = None
            self._t2v_last_dir = None
            self._t2v_render_cards()

    def t2v_import_txt(self, path: str | Path | None = None):
        if self._t2v_busy:
            return
        if path is None:
            path = filedialog.askopenfilename(filetypes=[('Prompt Text', '*.txt'), ('Tất cả', '*.*')])
        if not path:
            return
        try:
            raw = Path(path).read_text(encoding='utf-8')
            chars, scenes = parse_prompt_txt(raw, default_duration=self._t2v_duration_int())
        except Exception as exc:
            messagebox.showerror('Nạp .txt', f'Không đọc được tệp prompt: {exc}')
            return
        if not scenes:
            messagebox.showwarning('Nạp .txt', 'Không tìm thấy cảnh nào trong tệp .txt.')
            return
        if chars:
            self._t2v_set_characters(chars)
        self._t2v_scenes = scenes
        self._t2v_last_merged = None
        self._t2v_last_dir = None
        self._t2v_render_cards()
        self.t2v_status_var.set(f'Đã nạp {len(scenes)} cảnh từ {Path(path).name}')
        self._t2v_append_log(f'Đã nạp {len(scenes)} cảnh từ {path}')

    def t2v_export_txt(self, path: str | Path | None = None):
        self._t2v_sync_cards_from_widgets()
        if not self._t2v_scenes:
            messagebox.showinfo('Xuất .txt', 'Chưa có cảnh nào để xuất.')
            return
        if path is None:
            path = filedialog.asksaveasfilename(defaultextension='.txt', filetypes=[('Prompt Text', '*.txt')])
        if not path:
            return
        try:
            content = export_prompt_txt(self._t2v_get_characters(), self._t2v_scenes)
            Path(path).write_text(content, encoding='utf-8')
            self._t2v_append_log(f'Đã xuất kịch bản đầy đủ (kèm VOICE) → {path}')
        except Exception as exc:
            messagebox.showerror('Xuất .txt', str(exc))

    def t2v_download_sample(self, path: str | Path | None = None):
        if path is None:
            path = filedialog.asksaveasfilename(
                initialfile='DoRa_Prompt_Mau.txt', defaultextension='.txt',
                filetypes=[('Prompt Text', '*.txt')],
            )
        if not path:
            return
        try:
            Path(path).write_text(SAMPLE_PROMPT_TEMPLATE, encoding='utf-8')
            self._t2v_append_log(f'Đã lưu tệp mẫu chuẩn → {path}')
            if messagebox.askyesno('Tệp mẫu prompt', 'Đã lưu tệp mẫu chuẩn! Bạn có muốn nạp ngay 3 cảnh mẫu lên bảng để thử không?'):
                self.t2v_import_txt(path)
        except Exception as exc:
            messagebox.showerror('Mẫu .txt', str(exc))

    def t2v_save_project(self, path: str | Path | None = None):
        self._t2v_sync_cards_from_widgets()
        if path is None:
            path = filedialog.asksaveasfilename(defaultextension='.dora.json', filetypes=[('DoRa Storyboard', '*.json')])
        if not path:
            return
        try:
            proj = StoryboardProject(
                characters=self._t2v_get_characters(),
                prefix=self.t2v_prefix.get().strip(),
                aspect_ratio=self.t2v_ratio.get(),
                duration=self._t2v_duration_int(),
                resolution=self.t2v_resolution.get(),
                provider=self._t2v_active_provider,
                visual_style=self.t2v_visual_style.get(),
                auto_merge=bool(self.t2v_auto_merge.get()),
                add_narration=bool(self.t2v_add_narration.get()),
                burn_subtitles=bool(self.t2v_burn_sub.get()),
                orig_audio_vol=self._t2v_orig_vol_float(),
                source_url=self.t2v_source_url.get().strip(),
                source_title=self._t2v_source_title,
                scenes=self._t2v_scenes,
            )
            save_t2v_project(Path(path), proj)
            self._t2v_append_log(f'Đã lưu dự án storyboard → {path}')
        except Exception as exc:
            messagebox.showerror('Lưu dự án', str(exc))

    def t2v_load_project(self, path: str | Path | None = None):
        if self._t2v_busy:
            return
        if path is None:
            path = filedialog.askopenfilename(filetypes=[('DoRa Storyboard', '*.json'), ('Tất cả', '*.*')])
        if not path:
            return
        try:
            proj = load_t2v_project(Path(path))
        except Exception as exc:
            messagebox.showerror('Mở dự án', f'Không mở được tệp dự án: {exc}')
            return
        self._t2v_set_characters(proj.characters)
        self.t2v_prefix.set(proj.prefix)
        self.t2v_ratio.set(proj.aspect_ratio)
        self.t2v_duration.set(f'{proj.duration}s')
        self.t2v_resolution.set(proj.resolution)
        self.t2v_auto_merge.set(proj.auto_merge)
        self.t2v_add_narration.set(proj.add_narration)
        self.t2v_burn_sub.set(proj.burn_subtitles)
        self.t2v_orig_vol.set(f'{int(round(proj.orig_audio_vol * 100))}%')
        self.t2v_source_url.set(proj.source_url)
        self._t2v_source_title = proj.source_title
        if proj.visual_style in self._t2v_style_keys:
            self.t2v_visual_style.set(proj.visual_style)
            self.t2v_style_combo.current(self._t2v_style_keys.index(proj.visual_style))
        if proj.provider in T2V_PROVIDERS:
            self._select_t2v_provider(proj.provider)
        self._t2v_scenes = proj.scenes
        self._t2v_last_dir = None
        self._t2v_last_merged = None
        self._t2v_render_cards()
        self.t2v_status_var.set(f'Đã mở dự án ({len(proj.scenes)} cảnh) từ {Path(path).name}')

    def _t2v_resolve_script_llm(self) -> tuple[str, str, str, str]:
        self._stash_current_provider()
        self._t2v_stash_provider()
        prov = self._active_provider
        cfgs = self._provider_configs
        if prov == 'ollama':
            c = cfgs['ollama']
            return 'ollama', c.get('model') or PROVIDER_DEFAULTS['ollama']['model'], c.get('base_url') or PROVIDER_DEFAULTS['ollama']['base_url'], ''
        if prov in ('gemini', 'openai') and cfgs.get(prov, {}).get('api_key', '').strip():
            c = cfgs[prov]
            return prov, c.get('model') or PROVIDER_DEFAULTS[prov]['model'], c.get('base_url') or PROVIDER_DEFAULTS[prov]['base_url'], c['api_key'].strip()
        # Smart fallback: try saved Gemini key (Tab 1 or Tab 2), then saved Groq/OpenAI key
        gem_key = (
            cfgs.get('gemini', {}).get('api_key', '').strip()
            or self._t2v_provider_configs.get('gemini_omni', {}).get('api_key', '').strip()
            or self._t2v_provider_configs.get('gemini_storyboard', {}).get('api_key', '').strip()
        )
        if gem_key:
            return 'gemini', cfgs.get('gemini', {}).get('model') or PROVIDER_DEFAULTS['gemini']['model'], '', gem_key
        oa_key = cfgs.get('openai', {}).get('api_key', '').strip()
        if oa_key:
            c = cfgs['openai']
            return 'openai', c.get('model') or PROVIDER_DEFAULTS['openai']['model'], c.get('base_url') or PROVIDER_DEFAULTS['openai']['base_url'], oa_key
        raise RuntimeError(
            'Chưa có API Key AI để phân tích kịch bản chia cảnh.\n'
            'Hãy nhập Gemini API Key miễn phí (ở Tab 1 hoặc ô Key bên phải), hoặc Groq / Ollama ở Tab 1.'
        )

    def _t2v_resolve_video_key(self, provider: str) -> str:
        self._stash_current_provider()
        self._t2v_stash_provider()
        key = self.t2v_api_key.get().strip()
        if not key and provider in ('gemini_omni', 'gemini_storyboard'):
            key = self._provider_configs.get('gemini', {}).get('api_key', '').strip()
        return key

    def t2v_read_script(self):
        if self._t2v_busy or (self._t2v_worker and self._t2v_worker.is_alive()):
            return
        source = self.t2v_source_url.get().strip()
        if not source:
            messagebox.showerror('Đọc kịch bản', 'Hãy dán link YouTube / video hoặc bấm "File" để chọn video trên máy.')
            return
        try:
            llm_prov, llm_model, llm_url, llm_key = self._t2v_resolve_script_llm()
        except Exception as exc:
            messagebox.showerror('Thiếu API Key AI', str(exc))
            return
        self._t2v_persist_settings()
        cookies_raw = self.cookies.get().strip().strip('"').strip()
        cookies_path = Path(cookies_raw).expanduser() if cookies_raw else None
        if cookies_path and not cookies_path.is_file():
            cookies_path = None
        whisper_model = self.whisper.get() or 'small'
        scene_count = self.t2v_scene_count.get() or 'Tự động'
        visual_style = self.t2v_visual_style.get() or 'cinematic'
        aspect_ratio = self.t2v_ratio.get() or '16:9'
        duration = self._t2v_duration_int()

        self._t2v_stop.clear()
        self._t2v_set_busy(True)
        self.t2v_progress.set(10.0)
        self.t2v_status_var.set('Đang đọc kịch bản từ nguồn video…')
        self._t2v_append_log(f'--- Bắt đầu đọc kịch bản: {source} ---')

        def job():
            try:
                title, transcript = extract_script_from_source(
                    source,
                    cookies_file=cookies_path,
                    whisper_model=whisper_model,
                    stop=self._t2v_stop,
                    log=lambda m: (self._emit_t2v('log', m), self._emit_t2v('status', m)),
                )
                self._emit_t2v('progress', 55.0)
                chars, scenes = generate_storyboard_from_script(
                    transcript,
                    title=title,
                    scene_count=scene_count,
                    visual_style=visual_style,
                    aspect_ratio=aspect_ratio,
                    target_duration=duration,
                    llm_provider=llm_prov,
                    llm_model=llm_model,
                    llm_base_url=llm_url,
                    llm_api_key=llm_key,
                    stop=self._t2v_stop,
                    log=lambda m: (self._emit_t2v('log', m), self._emit_t2v('status', m)),
                )
                self._emit_t2v('script_ready', (title, chars, scenes))
                self._emit_t2v('done', (f'Đã chia {len(scenes)} cảnh từ "{title[:50]}" — bấm "📋 Copy" dán sang muse.ai hoặc "▶ Tạo API"!', None))
            except Cancelled as exc:
                self._emit_t2v('done', (str(exc), None))
            except Exception as exc:
                self._emit_t2v('done', (None, str(exc)))

        self._t2v_worker = threading.Thread(target=job, daemon=True)
        self._t2v_worker.start()

    def _t2v_run_single(self, idx: int):
        self._t2v_start_generation(indices=[idx], trigger_merge=False)

    def t2v_run_all(self):
        if self._t2v_busy or (self._t2v_worker and self._t2v_worker.is_alive()):
            return
        self._t2v_sync_cards_from_widgets()
        if not self._t2v_scenes:
            messagebox.showerror('Tạo video AI', 'Chưa có cảnh nào. Hãy đọc kịch bản từ YouTube hoặc nạp tệp .txt trước.')
            return
        missing = [i for i, sc in enumerate(self._t2v_scenes) if not (sc.video_path and Path(sc.video_path).is_file())]
        ready_cnt = len(self._t2v_scenes) - len(missing)
        if not missing:
            # Every scene already has a loaded clip (e.g. from muse.ai) -> jump straight to post-production & merge!
            self.t2v_merge_now()
            return
        targets: list[int] | None = None
        if ready_cnt > 0:
            only_missing = messagebox.askyesno(
                'Chế độ Hybrid (giữ clip đã nạp)',
                f'Đã có {ready_cnt}/{len(self._t2v_scenes)} cảnh có sẵn clip (từ muse.ai / Google Flow).\n\n'
                f'• Chọn CÓ để CHỈ tạo {len(missing)} cảnh còn thiếu (giữ nguyên clip đã nạp).\n'
                f'• Chọn KHÔNG để tạo mới lại toàn bộ {len(self._t2v_scenes)} cảnh.',
            )
            if only_missing:
                targets = missing
        self._t2v_start_generation(indices=targets, trigger_merge=bool(self.t2v_auto_merge.get()))

    def _t2v_start_generation(self, *, indices: list[int] | None, trigger_merge: bool):
        if self._t2v_busy or (self._t2v_worker and self._t2v_worker.is_alive()):
            return
        self._t2v_sync_cards_from_widgets()
        if not self._t2v_scenes:
            messagebox.showerror('Tạo video AI', 'Chưa có cảnh nào. Hãy đọc kịch bản từ YouTube hoặc nạp tệp .txt trước.')
            return
        targets = list(range(len(self._t2v_scenes))) if indices is None else [i for i in indices if 0 <= i < len(self._t2v_scenes)]
        if not targets:
            return
        provider = self._t2v_active_provider
        model = self.t2v_model.get().strip() or T2V_PROVIDER_DEFAULTS[provider]['model']
        api_key = self._t2v_resolve_video_key(provider)
        if provider in ('gemini_omni', 'gemini_storyboard', 'fal') and not api_key:
            messagebox.showerror(
                'Thiếu API Key',
                f'Chưa có API Key cho {T2V_PROVIDER_LABELS[provider]}.\n'
                'Hãy dán key vào ô Key, chọn "Pollinations (Free)", hoặc bấm "📋 Copy" dán sang muse.ai rồi nạp clip về!',
            )
            return
        out_root_str = self.t2v_output.get().strip().strip('"').strip()
        if not out_root_str:
            messagebox.showerror('Thư mục xuất', 'Hãy chọn thư mục lưu video kết quả.')
            return
        add_narr = bool(self.t2v_add_narration.get())
        burn_sub = bool(self.t2v_burn_sub.get())
        orig_vol = self._t2v_orig_vol_float()
        tts_opts = None
        if add_narr:
            try:
                tts_opts = self._voice_options()
            except Exception as exc:
                messagebox.showerror('Giọng đọc Việt', str(exc))
                return

        self._t2v_persist_settings()
        characters = self._t2v_get_characters()
        prefix = self.t2v_prefix.get().strip()
        ratio = self.t2v_ratio.get() or '16:9'
        dur = self._t2v_duration_int()
        res = self.t2v_resolution.get() or '720p'
        hw_encode = bool(self.hw_encode.get())
        run_dir = (
            self._t2v_last_dir
            if (indices is not None and self._t2v_last_dir and self._t2v_last_dir.is_dir())
            else Path(out_root_str).expanduser() / f"T2V_{time.strftime('%Y%m%d_%H%M%S')}"
        )
        all_cards = [SceneCard.from_dict(s.to_dict()) for s in self._t2v_scenes]

        self._t2v_stop.clear()
        self._t2v_set_busy(True)
        self.t2v_progress.set(0.0)
        self.t2v_status_var.set(f'Đang tạo {len(targets)} cảnh bằng {T2V_PROVIDER_LABELS[provider]}…')
        self._t2v_append_log(f'--- Tạo {len(targets)} cảnh ({T2V_PROVIDER_LABELS[provider]} · {ratio} · {dur}s) → {run_dir} ---')

        def job():
            ok_count = fail_count = 0
            try:
                run_dir.mkdir(parents=True, exist_ok=True)
                self._emit_t2v('run_dir', str(run_dir))
                total = len(targets)
                for step_i, card_idx in enumerate(targets, 1):
                    if self._t2v_stop.is_set():
                        raise Cancelled('Đã dừng theo yêu cầu.')
                    card_copy = all_cards[card_idx]
                    self._emit_t2v('scene_update', (card_idx, 'Đang tạo…', '', ''))
                    self._emit_t2v('status', f'Cảnh {card_idx + 1}/{len(all_cards)} ({step_i}/{total}) · Đang gọi {T2V_PROVIDER_LABELS[provider]}…')
                    clip_dest = run_dir / f'scene_{card_idx + 1:02d}.mp4'
                    # For Pollinations / Nano Banana image-to-video, auto-fit duration to Vietnamese narration length
                    scene_dur = dur
                    if add_narr and provider in ('pollinations', 'gemini_storyboard') and card_copy.narration.strip():
                        est = max(dur, min(30, round(len(card_copy.narration.split()) / 2.7) + 1))
                        scene_dur = est
                    try:
                        # Keep raw clips clean when auto-merging; merge_storyboard_video applies unified TTS + subtitles non-destructively!
                        out_clip = generate_scene_video(
                            card_copy, clip_dest,
                            provider=provider, model=model, api_key=api_key,
                            characters=characters, prefix=prefix,
                            aspect_ratio=ratio, duration=scene_dur, resolution=res,
                            motion_index=card_idx, hw_encode=hw_encode,
                            add_narration=(add_narr and not trigger_merge),
                            tts_opts=tts_opts,
                            stop=self._t2v_stop,
                            log=lambda m: self._emit_t2v('log', m),
                        )
                    except Cancelled:
                        self._emit_t2v('scene_update', (card_idx, 'Đã dừng', '', ''))
                        raise
                    except Exception as exc:
                        fail_count += 1
                        self._emit_t2v('scene_update', (card_idx, '✕ Lỗi', '', str(exc)))
                        self._emit_t2v('log', f'Cảnh #{card_idx + 1} lỗi: {exc}')
                    else:
                        ok_count += 1
                        all_cards[card_idx].video_path = str(out_clip)
                        self._emit_t2v('scene_update', (card_idx, '✓ Hoàn tất', str(out_clip), ''))
                        self._emit_t2v('log', f'✓ Cảnh #{card_idx + 1} xong → {out_clip.name}')
                    pct = (step_i / total) * (75.0 if trigger_merge else 100.0)
                    self._emit_t2v('progress', pct)

                merged_note = ''
                if trigger_merge and not self._t2v_stop.is_set():
                    ready_cards = [c for c in all_cards if c.video_path and Path(c.video_path).is_file()]
                    if ready_cards:
                        self._emit_t2v('status', f'Hậu kỳ: lồng tiếng, phụ đề & ghép {len(ready_cards)} cảnh…')
                        final_mp4 = run_dir / 'final_merged.mp4'
                        res_info = merge_storyboard_video(
                            all_cards, final_mp4,
                            aspect_ratio=ratio, resolution=res, hw_encode=hw_encode,
                            add_narration=add_narr, burn_subtitles=burn_sub,
                            orig_audio_vol=orig_vol, tts_opts=tts_opts,
                            stop=self._t2v_stop,
                            log=lambda m: self._emit_t2v('log', m),
                            progress=lambda p: self._emit_t2v('progress', 75.0 + 0.25 * p),
                        )
                        self._emit_t2v('merged', str(res_info['video']))
                        merged_note = f" · Đã xuất: {final_mp4.name} ({res_info['duration']:.1f}s)"
                self._emit_t2v('progress', 100.0)
                self._emit_t2v('done', (f'Hoàn tất: {ok_count} cảnh thành công, {fail_count} lỗi{merged_note}', None))
            except Cancelled as exc:
                self._emit_t2v('done', (str(exc), None))
            except Exception as exc:
                self._emit_t2v('done', (None, str(exc)))

        self._t2v_worker = threading.Thread(target=job, daemon=True)
        self._t2v_worker.start()

    def t2v_merge_now(self):
        if self._t2v_busy or (self._t2v_worker and self._t2v_worker.is_alive()):
            return
        self._t2v_sync_cards_from_widgets()
        ready_cnt = sum(1 for sc in self._t2v_scenes if sc.video_path and Path(sc.video_path).is_file())
        if ready_cnt == 0:
            messagebox.showinfo(
                'Ghép & Xuất MP4',
                'Chưa có cảnh nào được nạp hoặc tạo clip.\n'
                'Hãy bấm "📥 Nạp clip" để chọn các clip MP4 tải từ muse.ai / Google Flow, hoặc bấm "▶ Tạo API".',
            )
            return
        total_cnt = len(self._t2v_scenes)
        if ready_cnt < total_cnt:
            proceed = messagebox.askyesno(
                'Ghép & Xuất MP4',
                f'Hiện mới có {ready_cnt}/{total_cnt} cảnh đã có clip (còn {total_cnt - ready_cnt} cảnh chưa nạp).\n\n'
                f'Bạn có muốn ghép trước {ready_cnt} cảnh đã sẵn sàng không?',
            )
            if not proceed:
                return
        add_narr = bool(self.t2v_add_narration.get())
        burn_sub = bool(self.t2v_burn_sub.get())
        orig_vol = self._t2v_orig_vol_float()
        tts_opts = None
        if add_narr:
            try:
                tts_opts = self._voice_options()
            except Exception as exc:
                messagebox.showerror('Giọng đọc Việt', str(exc))
                return

        self._t2v_persist_settings()
        ratio = self.t2v_ratio.get() or '16:9'
        res = self.t2v_resolution.get() or '720p'
        hw_encode = bool(self.hw_encode.get())
        out_root_str = self.t2v_output.get().strip().strip('"').strip()
        if self._t2v_last_dir and self._t2v_last_dir.is_dir():
            out_dir = self._t2v_last_dir
        elif out_root_str:
            out_dir = Path(out_root_str).expanduser() / f"T2V_{time.strftime('%Y%m%d_%H%M%S')}"
        else:
            out_dir = Path.home() / 'DoRaStudio' / 'TextToVideo' / f"T2V_{time.strftime('%Y%m%d_%H%M%S')}"
        final_mp4 = out_dir / 'final_merged.mp4'
        scenes_snapshot = [SceneCard.from_dict(s.to_dict()) for s in self._t2v_scenes]

        self._t2v_stop.clear()
        self._t2v_set_busy(True)
        self.t2v_progress.set(5.0)
        self.t2v_status_var.set(f'Hậu kỳ & ghép {ready_cnt} cảnh (lồng Việt + phụ đề + MP4)…')
        self._t2v_append_log(f'--- Bắt đầu hậu kỳ & ghép {ready_cnt}/{len(scenes_snapshot)} cảnh → {out_dir} ---')

        def job():
            try:
                out_dir.mkdir(parents=True, exist_ok=True)
                self._emit_t2v('run_dir', str(out_dir))
                res_info = merge_storyboard_video(
                    scenes_snapshot, final_mp4,
                    aspect_ratio=ratio, resolution=res, hw_encode=hw_encode,
                    add_narration=add_narr, burn_subtitles=burn_sub,
                    orig_audio_vol=orig_vol, tts_opts=tts_opts,
                    stop=self._t2v_stop,
                    log=lambda m: self._emit_t2v('log', m),
                    progress=lambda p: self._emit_t2v('progress', p),
                )
                self._emit_t2v('merged', str(res_info['video']))
                self._emit_t2v('progress', 100.0)
                srt_note = ' (+ subtitle_vi.srt)' if res_info.get('srt') else ''
                self._emit_t2v('done', (
                    f"✓ Hoàn tất {res_info['scene_count']} cảnh ({res_info['duration']:.1f}s) → {final_mp4.name}{srt_note}",
                    None,
                ))
            except Cancelled as exc:
                self._emit_t2v('done', (str(exc), None))
            except Exception as exc:
                self._emit_t2v('done', (None, str(exc)))

        self._t2v_worker = threading.Thread(target=job, daemon=True)
        self._t2v_worker.start()

    def t2v_cancel(self):
        self._t2v_stop.set()
        if hasattr(self, 't2v_stop_btn'):
            self.t2v_stop_btn.configure(state='disabled')
        self.t2v_status_var.set('Đang dừng tác vụ Text-to-Video…')

    def close(self):
        t2v_worker = getattr(self, '_t2v_worker', None)
        if (self.worker and self.worker.is_alive()) or (isinstance(t2v_worker, threading.Thread) and t2v_worker.is_alive()):
            messagebox.showinfo('Đang xử lý', 'Bấm Dừng để kết thúc tiến trình xử lý trước khi đóng.')
            return
        if isinstance(getattr(self, '_provider_configs', None), dict):
            self._persist_settings()
        if isinstance(getattr(self, '_t2v_provider_configs', None), dict):
            self._t2v_persist_settings()
        self.after_cancel(self.poll_timer)
        self.after_cancel(self.update_timer)
        self.destroy()


if __name__ == '__main__':
    _enable_windows_polish()
    App().mainloop()
