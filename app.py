from __future__ import annotations
import json, math, os, sqlite3, subprocess, sys, tempfile, threading, time, traceback, webbrowser
from contextlib import closing, contextmanager
from collections import deque
from pathlib import Path
from tkinter import (
    Tk, Toplevel, TclError, StringVar, BooleanVar, DoubleVar, IntVar,
    Text, Frame, Label, Entry, Canvas, Menu, END, messagebox, filedialog, simpledialog, ttk,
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
    generate_storyboard_from_youtube_gemini, is_youtube_url,
    load_t2v_project, load_t2v_settings, match_clips_to_scenes, merge_scene_videos,
    merge_storyboard_video, parse_prompt_txt, save_t2v_project, save_t2v_settings,
)
from updater import apply_code_patch, check_for_update, download_installer, launch_installer, relaunch_app
from version import APP_VERSION, RUNTIME_VERSION


THEME = {
    'bg': '#070B14',
    'sidebar': '#0B1120',
    'header': '#0B1120',
    'card': '#101828',
    'card_alt': '#141F35',
    'card_hover': '#192640',
    'border': '#1D293D',
    'border_strong': '#2A3B56',
    'border_focus': '#38BDF8',
    'input_bg': '#080D18',
    'input_border': '#22314A',
    'text': '#F1F5F9',
    'muted': '#94A3B8',
    'dim': '#64748B',
    'accent': '#2563EB',
    'accent_hover': '#3B82F6',
    'accent_glow': '#60A5FA',
    'accent_soft': '#13254B',
    'violet': '#C4B5FD',
    'violet_soft': '#24144B',
    'cyan': '#38BDF8',
    'cyan_soft': '#0C2B42',
    'success': '#10B981',
    'success_soft': '#063B2C',
    'warning': '#F59E0B',
    'warning_hover': '#FBBF24',
    'warning_soft': '#3B2506',
    'danger': '#EF4444',
    'danger_hover': '#F87171',
    'btn': '#162033',
    'btn_hover': '#22314C',
    'btn_disabled_bg': '#101726',
    'btn_disabled_fg': '#475569',
}

UI_FONT = 'Segoe UI' if sys.platform == 'win32' else 'DejaVu Sans'
MONO_FONT = 'Cascadia Mono' if sys.platform == 'win32' else 'DejaVu Sans Mono'
PLACEHOLDER_TEXT = (
    'Dán link YouTube, Douyin, TikTok... (mỗi dòng 1 link)\n'
    'hoặc bấm "+ Thêm file" để chọn video có sẵn trên máy.'
)
PIPELINE_STEPS = ('Tải video', 'Nhận diện', 'Dịch AI', 'Lồng tiếng', 'Xuất MP4')

NAV_PAGES = ('dub', 't2v', 'voice', 'ai', 'library')
NAV_SECTIONS = (
    ('STUDIO', (
        ('dub', '◉', 'Dịch & Lồng tiếng'),
        ('t2v', '▶', 'Text → Video AI'),
    )),
    ('TÙY BIẾN AI', (
        ('voice', '∿', 'Phòng Giọng nói'),
        ('ai', '✦', 'AI & Xuất Video'),
    )),
    ('QUẢN LÝ', (
        ('library', '▤', 'Thư viện & Hệ thống'),
    )),
)
NAV_META = {
    'dub': ('Dịch & Lồng tiếng', 'Dán link hoặc chọn video → bấm Bắt đầu. Toàn bộ cấu hình AI đã sẵn sàng.'),
    't2v': ('Text → Video AI', 'Đọc kịch bản YouTube → chia cảnh đồng nhất → tạo clip 0đ trên muse.ai / Flow & ghép MP4.'),
    'voice': ('Phòng Giọng nói', 'Nhân bản giọng nói cá nhân Offline (VieNeu 48kHz) hoặc chọn giọng Việt tự nhiên.'),
    'ai': ('AI & Xuất Video', 'Chọn nhanh 1 trong 3 chế độ có sẵn hoặc tùy chỉnh chi tiết Bộ dịch, Âm thanh & Video AI.'),
    'library': ('Thư viện & Hệ thống', 'Xem lại lịch sử video đã xuất, thư mục lưu trữ, tăng tốc GPU và cập nhật phần mềm.'),
}
SMART_PRESETS = (
    ('fast', 'Siêu tốc', '~2x nhanh', 'Whisper base · Tách nhạc 2s · Xuất nhanh'),
    ('balanced', 'Cân bằng', 'Khuyên dùng', 'Whisper small · Demucs · Dịch & Rà soát'),
    ('max', 'Chất lượng cao', 'Studio', 'Whisper medium · Xem ảnh · Duyệt sub'),
)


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
        state='normal', parent_bg=None, glow=False,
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
        self._glow = glow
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
            outline = self._border_color or (THEME['accent_glow'] if self._glow else fill)
        _round_rect(self, 1, 1, w - 1, h - 1, radius=self._radius, fill=fill, outline=outline, width=1)
        if self._glow and self._state == 'normal' and w > 24:
            self.create_line(
                self._radius + 2, 2, w - self._radius - 2, 2,
                fill=THEME['cyan'] if self._hover else THEME['accent_glow'], width=1,
            )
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
        if 'glow' in kw:
            self._glow = bool(kw.pop('glow'))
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


class SidebarNavItem(Canvas):
    """Sleek left-rail navigation item with active glowing accent indicator and optional badge."""
    def __init__(self, master, icon: str, label: str, command=None, *, parent_bg=None):
        bg = parent_bg or THEME['sidebar']
        super().__init__(master, width=200, height=38, bg=bg, highlightthickness=0, bd=0, cursor='hand2')
        self._icon = icon
        self._label = label
        self._command = command
        self._active = False
        self._hover = False
        self._badge = ''
        self.bind('<Configure>', lambda e: self._draw())
        self.bind('<Enter>', self._on_enter)
        self.bind('<Leave>', self._on_leave)
        self.bind('<ButtonRelease-1>', self._on_click)
        self._draw()

    def set_active(self, active: bool):
        active = bool(active)
        if self._active != active:
            self._active = active
            self._draw()

    def set_badge(self, badge: str):
        text = str(badge or '')
        if self._badge != text:
            self._badge = text
            self._draw()

    def _on_enter(self, _):
        self._hover = True
        self._draw()

    def _on_leave(self, _):
        self._hover = False
        self._draw()

    def _on_click(self, event):
        if self._command and 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
            self._command()

    def _draw(self):
        self.delete('all')
        w = max(80, self.winfo_width() if self.winfo_width() > 1 else 200)
        h = max(32, self.winfo_height() if self.winfo_height() > 1 else 38)
        if self._active:
            fill = THEME['accent_soft']
            outline = '#254C90'
            icon_fg = THEME['cyan']
            lbl_fg = THEME['text']
            lbl_font = (UI_FONT, 9, 'bold')
        elif self._hover:
            fill = THEME['card']
            outline = THEME['border']
            icon_fg = THEME['cyan']
            lbl_fg = THEME['text']
            lbl_font = (UI_FONT, 9, 'bold')
        else:
            fill = THEME['sidebar']
            outline = THEME['sidebar']
            icon_fg = THEME['dim']
            lbl_fg = THEME['muted']
            lbl_font = (UI_FONT, 9)

        _round_rect(self, 1, 1, w - 1, h - 1, radius=10, fill=fill, outline=outline, width=1)
        if self._active:
            _round_rect(self, 2, 8, 5, h - 8, radius=2, fill=THEME['cyan'], outline='')
        cy = h / 2
        self.create_text(21, cy, text=self._icon, fill=icon_fg, font=(UI_FONT, 10, 'bold'))
        self.create_text(38, cy, text=self._label, fill=lbl_fg, font=lbl_font, anchor='w')
        if self._badge:
            bx2 = w - 8
            bx1 = bx2 - max(22, len(self._badge) * 7 + 10)
            _round_rect(self, bx1, cy - 9, bx2, cy + 9, radius=6, fill=THEME['input_bg'], outline=THEME['border_strong'], width=1)
            self.create_text((bx1 + bx2) / 2, cy, text=self._badge, fill=THEME['cyan'], font=(MONO_FONT, 8, 'bold'))


class VoiceWaveCanvas(Canvas):
    """Animated high-tech audio spectrum visualizer for Voice Studio preview."""
    def __init__(self, master, *, height=54, parent_bg=None):
        bg = parent_bg or THEME['input_bg']
        super().__init__(master, height=height, bg=bg, highlightthickness=0, bd=0)
        self._active = False
        self._phase = 0.0
        self._timer = None
        self.bind('<Configure>', lambda e: self._draw())
        self._draw()

    def set_active(self, active: bool):
        active = bool(active)
        if self._active == active:
            return
        self._active = active
        if active:
            self._tick()
        else:
            self.stop()
            self._draw()

    def stop(self):
        self._active = False
        if self._timer is not None:
            try:
                self.after_cancel(self._timer)
            except TclError:
                pass
            self._timer = None

    def _tick(self):
        if not self._active:
            return
        try:
            if not self.winfo_exists():
                self._active = False
                return
        except TclError:
            self._active = False
            return
        self._phase += 0.24
        self._draw()
        self._timer = self.after(60, self._tick)

    def _draw(self):
        self.delete('all')
        w = max(120, self.winfo_width() if self.winfo_width() > 1 else 520)
        h = max(36, self.winfo_height() if self.winfo_height() > 1 else 54)
        bars = max(24, min(64, int(w // 10)))
        step = w / bars
        mid = h / 2
        for i in range(bars):
            norm = (i + 0.5) / bars
            env = math.sin(norm * math.pi)
            if self._active:
                amp = (0.22 + 0.74 * abs(math.sin(self._phase + i * 0.44) * math.cos(self._phase * 0.55 + i * 0.21))) * env
                color = THEME['cyan'] if i % 2 == 0 else THEME['accent_hover']
            else:
                amp = (0.14 + 0.24 * abs(math.sin(i * 0.58))) * env
                color = '#1F3352' if i % 3 == 0 else '#182741'
            bh = max(4.0, amp * (h - 10))
            x1 = i * step + step * 0.26
            x2 = x1 + max(3.0, step * 0.46)
            _round_rect(self, x1, mid - bh / 2, x2, mid + bh / 2, radius=2, fill=color, outline='')


class ToggleSwitch(Canvas):
    """Smooth modern pill toggle bound to a Tkinter BooleanVar."""
    def __init__(self, master, variable: BooleanVar, *, active_color=THEME['success'], parent_bg=None):
        bg = parent_bg or master.cget('bg')
        super().__init__(master, width=42, height=22, bg=bg, highlightthickness=0, bd=0, cursor='hand2')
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
        track = self.active_color if on else '#28354D'
        _round_rect(self, 1, 2, 41, 20, radius=9, fill=track, outline='')
        cx = 31 if on else 11
        self.create_oval(cx - 7, 4, cx + 7, 18, fill='#FFFFFF', outline='')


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
        _round_rect(self, pad, cy - 3, w - pad, cy + 3, radius=3, fill='#1D293D', outline='')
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
        h = max(6, self.winfo_height() if self.winfo_height() > 1 else 10)
        r = h / 2
        _round_rect(self, 0, 0, w, h, radius=r, fill='#1A263B', outline='')
        try:
            pct = max(0.0, min(100.0, float(self.var.get())))
        except (TclError, ValueError, TypeError):
            pct = 0.0
        if pct > 0:
            fill_w = max(h, w * pct / 100.0)
            color = THEME['success'] if pct >= 99.9 else THEME['cyan']
            _round_rect(self, 0, 0, fill_w, h, radius=r, fill=color, outline='')


class PipelineStepper(Canvas):
    """Visual 5-step glowing node indicator showing which stage of the video pipeline is active."""
    def __init__(self, master, *, parent_bg=None):
        bg = parent_bg or master.cget('bg')
        super().__init__(master, height=60, bg=bg, highlightthickness=0, bd=0)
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
        w = max(320, self.winfo_width() if self.winfo_width() > 1 else 580)
        n = len(PIPELINE_STEPS)
        pad = 48
        step_w = (w - 2 * pad) / max(1, n - 1)
        cy = 20
        for i in range(n - 1):
            x1 = pad + i * step_w
            x2 = pad + (i + 1) * step_w
            done_line = self._active > i and not (self._failed and self._active == i)
            color = THEME['success'] if done_line else '#1D293D'
            self.create_line(x1 + 14, cy, x2 - 14, cy, fill=color, width=2)
        for i, label in enumerate(PIPELINE_STEPS):
            cx = pad + i * step_w
            if self._active >= n or i < self._active:
                fill, outline, text_c, sym, lbl_c = THEME['success_soft'], THEME['success'], '#6EE7B7', '✓', THEME['text']
            elif i == self._active:
                if self._failed:
                    fill, outline, text_c, sym, lbl_c = '#3F1418', THEME['danger'], '#FCA5A5', '!', '#FCA5A5'
                else:
                    self.create_oval(cx - 16, cy - 16, cx + 16, cy + 16, fill='', outline='#1E4B85', width=2)
                    fill, outline, text_c, sym, lbl_c = THEME['accent_soft'], THEME['cyan'], THEME['cyan'], str(i + 1), THEME['cyan']
            else:
                fill, outline, text_c, sym, lbl_c = THEME['input_bg'], '#2A3B56', THEME['dim'], str(i + 1), THEME['muted']
            self.create_oval(cx - 12, cy - 12, cx + 12, cy + 12, fill=fill, outline=outline, width=1.5)
            self.create_text(cx, cy, text=sym, fill=text_c, font=(MONO_FONT, 8, 'bold'))
            self.create_text(cx, 46, text=label, fill=lbl_c, font=(UI_FONT, 8, 'bold' if i == self._active else 'normal'))


def _step_index_from_status(text: str) -> int:
    lower = text.lower()
    if any(k in lower for k in ('xuất video', 'video_vi_')):
        return 4
    if any(k in lower for k in ('piper', 'edge neural', 'vieneu', 'giọng mẫu', 'fpt.ai', 'viettel ai', 'lồng tiếng', 'chuẩn bị nhạc nền', 'tách nhạc nền nhanh', 'ghép âm thanh', 'render')):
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
        self.title(f'DoRa Studio {APP_VERSION} — AI Video Suite')
        self.geometry('1180x780')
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

        # Navigation & Studio summary state
        self._page_title_var = StringVar(value=NAV_META['dub'][0])
        self._page_sub_var = StringVar(value=NAV_META['dub'][1])
        self._quick_voice_var = StringVar(value='')
        self._quick_tr_var = StringVar(value='')
        self._voice_hero_title_var = StringVar(value='')
        self._voice_hero_badge_var = StringVar(value='')
        self._t2v_summary_var = StringVar(value='')
        self._rail_title_var = StringVar(value='Hệ thống sẵn sàng')
        self._rail_desc_var = StringVar(value='Lưu cục bộ · GPU Tự động')
        self._rail_pct_var = StringVar(value='')
        self._history_search_var = StringVar(value='')
        self._history_rows_cache: list[tuple] = []

        self._whisper_pills: dict[str, ModernButton] = {}
        self._music_pills: dict[str, ModernButton] = {}
        self._provider_pills: dict[str, ModernButton] = {}
        self._style_pills: dict[str, ModernButton] = {}
        self._tts_pills: dict[str, ModernButton] = {}
        self._tab_pills: dict[str, SidebarNavItem] = {}
        self._nav_items: dict[str, SidebarNavItem] = {}
        self._page_frames: dict[str, Frame] = {}
        self._page_scroll_canvases: dict[str, Canvas] = {}
        self._ai_subtab_btns: dict[str, ModernButton] = {}
        self._ai_subtab_frames: dict[str, Frame] = {}
        self._preset_cards: dict[str, dict] = {}
        self._active_tab = 'dub'
        self._active_ai_subtab = 'translate'
        self._log_open = False
        self._t2v_cons_open = False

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
        self.whisper.trace_add('write', lambda *_: (self._sync_whisper_pills(), self._sync_preset_indicators(), self._sync_quick_summaries()))
        self.music_mode.trace_add('write', lambda *_: (self._sync_preset_indicators(), self._sync_quick_summaries()))
        self.translator_vision.trace_add('write', lambda *_: self._sync_preset_indicators())
        self.translator_proofread.trace_add('write', lambda *_: self._sync_preset_indicators())
        self.review_subtitles.trace_add('write', lambda *_: self._sync_preset_indicators())
        for t2v_var in (self.t2v_ratio, self.t2v_resolution, self.t2v_orig_vol, self.t2v_add_narration, self.t2v_burn_sub):
            t2v_var.trace_add('write', lambda *_: self._sync_quick_summaries())
        self._history_search_var.trace_add('write', lambda *_: self._filter_embedded_history())

        self._sync_whisper_pills()
        self._sync_music_pills()
        self._sync_slider_labels()
        self._sync_translator_ui()
        self._sync_t2v_provider_ui()
        self._sync_preset_indicators()
        self._sync_quick_summaries()
        self._sync_rail_dock()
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
            'Voice.TCombobox', padding=(8, 5), arrowcolor=THEME['cyan'],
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
            background='#1D293D', troughcolor=THEME['input_bg'],
            bordercolor=THEME['input_bg'], arrowcolor=THEME['muted'], relief='flat',
        )
        style.map('Dark.Vertical.TScrollbar', background=[('active', '#2F415E')])
        style.configure(
            'Dark.Treeview',
            background=THEME['input_bg'], fieldbackground=THEME['input_bg'],
            foreground=THEME['text'], bordercolor=THEME['border'],
            rowheight=30, font=(UI_FONT, 9),
        )
        style.configure(
            'Dark.Treeview.Heading',
            background=THEME['card_alt'], foreground=THEME['text'],
            bordercolor=THEME['border'], relief='flat', font=(UI_FONT, 9, 'bold'),
        )
        style.map('Dark.Treeview', background=[('selected', THEME['accent_soft'])], foreground=[('selected', THEME['cyan'])])

    def _card(self, parent, title: str, subtitle: str = '', right_builder=None, *, pady=14, accent_border=False):
        outer = Frame(parent, bg=THEME['border_strong'] if accent_border else THEME['border'], padx=1, pady=1)
        inner_bg = THEME['card_alt'] if accent_border else THEME['card']
        inner = Frame(outer, bg=inner_bg, padx=16, pady=pady)
        inner.pack(fill='both', expand=True)
        if title or subtitle or right_builder:
            head = Frame(inner, bg=inner_bg)
            head.pack(fill='x', pady=(0, 9))
            if right_builder:
                right = Frame(head, bg=inner_bg)
                right.pack(side='right', anchor='ne', padx=(8, 0))
                right_builder(right)
            if title or subtitle:
                left = Frame(head, bg=inner_bg)
                left.pack(side='left', fill='x', expand=True)
                if title:
                    Label(left, text=title, bg=inner_bg, fg=THEME['text'], font=(UI_FONT, 11, 'bold')).pack(anchor='w')
                if subtitle:
                    sub_lbl = Label(
                        left, text=subtitle, bg=inner_bg, fg=THEME['muted'],
                        font=(UI_FONT, 8), anchor='w', justify='left', wraplength=480,
                    )
                    sub_lbl.pack(fill='x', pady=(1, 0))
                    sub_lbl.bind('<Configure>', lambda e, lbl=sub_lbl: lbl.configure(wraplength=max(1, e.width - 4)))
        body = Frame(inner, bg=inner_bg)
        body.pack(fill='both', expand=True)
        return outer, body

    def _styled_entry(self, parent, textvariable: StringVar, *, show: str = ''):
        wrap = Frame(parent, bg=THEME['input_border'], padx=1, pady=1)
        box = Frame(wrap, bg=THEME['input_bg'], padx=9, pady=5)
        box.pack(fill='both', expand=True)
        entry = Entry(
            box, textvariable=textvariable, bg=THEME['input_bg'], fg=THEME['text'],
            disabledbackground=THEME['card_alt'], disabledforeground=THEME['dim'],
            readonlybackground=THEME['card_alt'],
            insertbackground=THEME['cyan'], relief='flat', bd=0, font=(UI_FONT, 9),
            highlightthickness=0, show=show,
        )
        entry.pack(fill='x', expand=True)
        entry.bind('<FocusIn>', lambda e: wrap.configure(bg=THEME['border_focus']))
        entry.bind('<FocusOut>', lambda e: (wrap.configure(bg=THEME['input_border']), self._persist_settings()))
        return wrap, entry

    def _toggle_row(self, parent, title: str, subtitle: str, variable: BooleanVar, active_color=THEME['success'], *, parent_bg=None):
        bg = parent_bg or parent.cget('bg')
        row = Frame(parent, bg=bg)
        row.pack(fill='x', pady=4)
        switch = ToggleSwitch(row, variable, active_color=active_color, parent_bg=bg)
        switch.pack(side='right', padx=(12, 0))
        txt = Frame(row, bg=bg, cursor='hand2')
        txt.pack(side='left', fill='x', expand=True)
        lbl1 = Label(txt, text=title, bg=bg, fg=THEME['text'], font=(UI_FONT, 9, 'bold'), cursor='hand2')
        lbl1.pack(anchor='w')
        lbl2 = Label(txt, text=subtitle, bg=bg, fg=THEME['muted'], font=(UI_FONT, 8), cursor='hand2')
        lbl2.pack(anchor='w')
        for widget in (txt, lbl1, lbl2):
            widget.bind('<Button-1>', lambda e, sw=switch: sw.toggle())
        return row

    def _scrollable_page(self, parent, page_key: str, *, padx=20, pady=14):
        canvas = Canvas(parent, width=1, height=1, bg=THEME['bg'], bd=0, highlightthickness=0)
        bar = ttk.Scrollbar(parent, orient='vertical', command=canvas.yview, style='Dark.Vertical.TScrollbar')
        canvas.configure(yscrollcommand=bar.set, yscrollincrement=18)
        canvas.pack(side='left', fill='both', expand=True)
        panel = Frame(canvas, bg=THEME['bg'], padx=padx, pady=pady)
        panel.columnconfigure(0, weight=1)
        win_id = canvas.create_window(0, 0, anchor='nw', window=panel)

        def sync_scroll(_=None):
            canvas.configure(scrollregion=canvas.bbox('all'))
            need_bar = panel.winfo_reqheight() > max(1, canvas.winfo_height()) + 2
            if need_bar and not bar.winfo_ismapped():
                bar.pack(side='right', fill='y', padx=(0, 3))
            elif not need_bar and bar.winfo_ismapped():
                bar.pack_forget()
                canvas.yview_moveto(0.0)

        def on_cfg(event):
            canvas.itemconfigure(win_id, width=event.width)
            sync_scroll()

        canvas.bind('<Configure>', on_cfg)
        panel.bind('<Configure>', sync_scroll)
        self._page_scroll_canvases[page_key] = canvas
        return canvas, panel

    def _on_global_mousewheel(self, event):
        active = getattr(self, '_active_tab', 'dub')
        canvas = self._page_scroll_canvases.get(active)
        if canvas is None:
            return
        w_cls = ''
        try:
            w_cls = event.widget.winfo_class()
        except TclError:
            return
        if w_cls in ('Text', 'Treeview'):
            return
        if canvas.yview() != (0.0, 1.0):
            canvas.yview_scroll(-2 if event.delta > 0 else 2, 'units')

    def _bind_combo_no_scroll(self, combo, canvas_getter):
        def _scroll(event):
            cv = canvas_getter()
            if cv is not None and cv.yview() != (0.0, 1.0):
                cv.yview_scroll(-2 if event.delta > 0 else 2, 'units')
            return 'break'
        combo.bind('<MouseWheel>', _scroll)

    def _build_layout(self):
        # Root horizontal shell: Fixed Left Rail + Right Workspace
        shell = Frame(self, bg=THEME['bg'])
        shell.pack(fill='both', expand=True)
        shell.columnconfigure(1, weight=1)
        shell.rowconfigure(0, weight=1)

        # ==================== LEFT NAVIGATION RAIL ====================
        rail_outer = Frame(shell, bg=THEME['sidebar'], width=236)
        rail_outer.grid(row=0, column=0, sticky='ns')
        rail_outer.pack_propagate(False)
        Frame(shell, bg=THEME['border'], width=1).grid(row=0, column=0, sticky='nse')

        rail = Frame(rail_outer, bg=THEME['sidebar'], padx=12, pady=14)
        rail.pack(fill='both', expand=True)

        # Brand Header
        brand = Frame(rail, bg=THEME['sidebar'])
        brand.pack(fill='x', pady=(0, 14))
        logo = Canvas(brand, width=36, height=36, bg=THEME['sidebar'], highlightthickness=0, bd=0)
        logo.pack(side='left', padx=(0, 9))
        _round_rect(logo, 2, 2, 34, 34, radius=10, fill=THEME['accent'], outline=THEME['cyan'], width=1.5)
        logo.create_polygon(14, 11, 14, 25, 25, 18, fill='#FFFFFF', outline='')

        title_col = Frame(brand, bg=THEME['sidebar'])
        title_col.pack(side='left', fill='x', expand=True)
        top_brand = Frame(title_col, bg=THEME['sidebar'])
        top_brand.pack(anchor='w')
        Label(top_brand, text='DoRa Studio', bg=THEME['sidebar'], fg=THEME['text'], font=(UI_FONT, 11, 'bold')).pack(side='left')
        v_badge = Frame(top_brand, bg=THEME['card'], padx=5, pady=1, highlightbackground=THEME['border_strong'], highlightthickness=1)
        v_badge.pack(side='left', padx=(5, 0))
        Label(v_badge, text=f'v{APP_VERSION}', bg=THEME['card'], fg=THEME['cyan'], font=(MONO_FONT, 7, 'bold')).pack()
        Label(title_col, text='AI Video Suite', bg=THEME['sidebar'], fg=THEME['dim'], font=(UI_FONT, 8)).pack(anchor='w')

        Frame(rail, bg=THEME['border'], height=1).pack(fill='x', pady=(0, 12))

        # Grouped Navigation Sections (5 streamlined destinations)
        nav_body = Frame(rail, bg=THEME['sidebar'])
        nav_body.pack(fill='both', expand=True)
        for sec_idx, (sec_title, items) in enumerate(NAV_SECTIONS):
            Label(
                nav_body, text=sec_title, bg=THEME['sidebar'], fg=THEME['dim'],
                font=(UI_FONT, 7, 'bold'), anchor='w',
            ).pack(fill='x', padx=(6, 0), pady=(0 if sec_idx == 0 else 12, 4))
            for key, icon, label in items:
                nav_btn = SidebarNavItem(
                    nav_body, icon, label, command=lambda k=key: self._switch_tab(k),
                    parent_bg=THEME['sidebar'],
                )
                nav_btn.pack(fill='x', pady=2)
                self._nav_items[key] = nav_btn
                self._tab_pills[key] = nav_btn

        # Bottom Live Engine Dock (Always visible across all pages!)
        Frame(rail, bg=THEME['border'], height=1).pack(fill='x', pady=(10, 10))
        dock_outer = Frame(rail, bg=THEME['border'], padx=1, pady=1)
        dock_outer.pack(fill='x', pady=(0, 8))
        dock = Frame(dock_outer, bg=THEME['card'], padx=10, pady=9)
        dock.pack(fill='x')

        dock_top = Frame(dock, bg=THEME['card'])
        dock_top.pack(fill='x')
        self._rail_dot = Canvas(dock_top, width=10, height=10, bg=THEME['card'], highlightthickness=0, bd=0)
        self._rail_dot.pack(side='left', padx=(0, 6), pady=(2, 0))
        self._rail_dot.create_oval(1, 1, 9, 9, fill=THEME['success'], outline='')
        Label(
            dock_top, textvariable=self._rail_title_var, bg=THEME['card'], fg=THEME['text'],
            font=(UI_FONT, 8, 'bold'), anchor='w',
        ).pack(side='left', fill='x', expand=True)
        Label(
            dock_top, textvariable=self._rail_pct_var, bg=THEME['card'], fg=THEME['cyan'],
            font=(MONO_FONT, 8, 'bold'),
        ).pack(side='right')

        Label(
            dock, textvariable=self._rail_desc_var, bg=THEME['card'], fg=THEME['muted'],
            font=(UI_FONT, 8), anchor='w', wraplength=175, justify='left',
        ).pack(fill='x', pady=(3, 0))

        self._rail_prog_var = DoubleVar(value=0.0)
        self._rail_prog_wrap = Frame(dock, bg=THEME['card'])
        RoundedProgressBar(self._rail_prog_wrap, self._rail_prog_var, height=6, parent_bg=THEME['card']).pack(fill='x', pady=(6, 4))
        self._rail_stop_btn = ModernButton(
            self._rail_prog_wrap, text='■ Dừng ngay', command=self._cancel_active_job,
            bg_color='#3F1418', hover_color=THEME['danger'], fg_color='#FCA5A5', border_color=THEME['danger'],
            width=160, height=24, radius=6, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
        )
        self._rail_stop_btn.pack(fill='x')

        self.updatebtn = ModernButton(
            rail, text=f'↻ Cập nhật · v{APP_VERSION}', command=lambda: self.check_updates(manual=True),
            width=196, height=34, radius=9, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['sidebar'],
            bg_color=THEME['card'], hover_color=THEME['btn_hover'], fg_color=THEME['muted'],
            border_color=THEME['border_strong'],
        )
        self.updatebtn.pack(fill='x')

        # ==================== RIGHT WORKSPACE ====================
        right_shell = Frame(shell, bg=THEME['bg'])
        right_shell.grid(row=0, column=1, sticky='nsew')
        right_shell.columnconfigure(0, weight=1)
        right_shell.rowconfigure(1, weight=1)

        # Clean Context Top Bar
        topbar = Frame(right_shell, bg=THEME['header'], padx=20, pady=11)
        topbar.grid(row=0, column=0, sticky='ew')
        Frame(right_shell, bg=THEME['border'], height=1).grid(row=0, column=0, sticky='sew')

        tb_left = Frame(topbar, bg=THEME['header'])
        tb_left.pack(side='left', fill='x', expand=True)
        Label(tb_left, textvariable=self._page_title_var, bg=THEME['header'], fg=THEME['text'], font=(UI_FONT, 13, 'bold')).pack(anchor='w')
        Label(tb_left, textvariable=self._page_sub_var, bg=THEME['header'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(anchor='w', pady=(1, 0))

        tb_right = Frame(topbar, bg=THEME['header'])
        tb_right.pack(side='right', padx=(12, 0))
        ModernButton(
            tb_right, text='Thư mục', command=self.open_output,
            width=82, height=32, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['header'],
            bg_color=THEME['card'], hover_color=THEME['btn_hover'], border_color=THEME['border_strong'],
        ).pack(side='right', padx=(6, 0))
        ModernButton(
            tb_right, text='▶ Xem gần nhất', command=self.preview,
            width=116, height=32, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['header'],
            bg_color=THEME['cyan_soft'], hover_color='#133C5C', fg_color=THEME['cyan'], border_color='#1D4E78',
        ).pack(side='right')

        # Page Container
        self._tab_container = Frame(right_shell, bg=THEME['bg'])
        self._tab_container.grid(row=1, column=0, sticky='nsew')

        # Build all 5 functional pages
        self._dub_frame = Frame(self._tab_container, bg=THEME['bg'])
        self._page_frames['dub'] = self._dub_frame
        self._build_dub_page(self._dub_frame)

        self._t2v_frame = Frame(self._tab_container, bg=THEME['bg'], padx=18, pady=12)
        self._page_frames['t2v'] = self._t2v_frame
        self._build_t2v_tab(self._t2v_frame)

        self._voice_frame = Frame(self._tab_container, bg=THEME['bg'])
        self._page_frames['voice'] = self._voice_frame
        self._build_voice_page(self._voice_frame)

        self._ai_frame = Frame(self._tab_container, bg=THEME['bg'])
        self._page_frames['ai'] = self._ai_frame
        self._build_ai_page(self._ai_frame)

        self._library_frame = Frame(self._tab_container, bg=THEME['bg'])
        self._page_frames['library'] = self._library_frame
        self._build_library_page(self._library_frame)

        self.bind('<MouseWheel>', self._on_global_mousewheel, add='+')

    # ==================== PAGE 1: DỊCH & LỒNG TIẾNG (2-CLICK STUDIO) ====================
    def _build_dub_page(self, parent: Frame):
        cv, panel = self._scrollable_page(parent, 'dub', padx=20, pady=14)
        self._dub_canvas = cv

        # Card 1: Hero Input & Quick Controls
        def _src_actions(bar):
            bg = THEME['card_alt']
            ModernButton(
                bar, text='Dán link', command=self.paste_clipboard,
                width=74, height=28, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=bg,
                bg_color=THEME['input_bg'], hover_color=THEME['btn_hover'], border_color=THEME['input_border'],
            ).pack(side='left', padx=(0, 5))
            ModernButton(
                bar, text='+ Chọn file', command=self.pick,
                width=88, height=28, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=bg,
                bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'], border_color=THEME['cyan'],
            ).pack(side='left', padx=(0, 5))
            ModernButton(
                bar, text='Xóa', command=self.clear_sources,
                width=46, height=28, radius=7, font=(UI_FONT, 8), parent_bg=bg,
                bg_color=THEME['input_bg'], hover_color=THEME['btn_hover'], fg_color=THEME['muted'], border_color=THEME['input_border'],
            ).pack(side='left')

        hero_card, hero_body = self._card(
            panel,
            'Bước 1 · Nhập nguồn Video',
            'Dán nhiều link YouTube, Douyin, TikTok (mỗi dòng 1 link) hoặc chọn file trên máy',
            right_builder=_src_actions,
            pady=14,
            accent_border=True,
        )
        hero_card.grid(row=0, column=0, sticky='ew', pady=(0, 12))

        src_wrap = Frame(hero_body, bg=THEME['input_border'], padx=1, pady=1)
        src_wrap.pack(fill='x')
        src_inner = Frame(src_wrap, bg=THEME['input_bg'], padx=10, pady=6)
        src_inner.pack(fill='both', expand=True)
        self.sources = Text(
            src_inner, height=4, wrap='none', font=(MONO_FONT, 9),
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

        src_meta = Frame(hero_body, bg=THEME['card_alt'])
        src_meta.pack(fill='x', pady=(5, 10))
        Label(src_meta, textvariable=self._source_count_var, bg=THEME['card_alt'], fg=THEME['cyan'], font=(UI_FONT, 8, 'bold')).pack(side='left')
        Label(src_meta, text='Tự động lọc URL sạch khi dán đoạn chia sẻ Douyin / TikTok', bg=THEME['card_alt'], fg=THEME['dim'], font=(UI_FONT, 8)).pack(side='right')

        # 3 Inline Quick-Select Tiles
        tiles = Frame(hero_body, bg=THEME['card_alt'])
        tiles.pack(fill='x', pady=(0, 12))
        for col_i in range(3):
            tiles.columnconfigure(col_i, weight=1, uniform='qtile')

        # Tile 1: Active Voice
        t1_out = Frame(tiles, bg=THEME['border'], padx=1, pady=1)
        t1_out.grid(row=0, column=0, sticky='nsew', padx=(0, 6))
        t1 = Frame(t1_out, bg=THEME['input_bg'], padx=10, pady=8)
        t1.pack(fill='both', expand=True)
        t1_hd = Frame(t1, bg=THEME['input_bg'])
        t1_hd.pack(fill='x')
        Label(t1_hd, text='Giọng lồng tiếng', bg=THEME['input_bg'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left')
        v_jump = Label(t1_hd, text='Đổi giọng →', bg=THEME['input_bg'], fg=THEME['cyan'], font=(UI_FONT, 8, 'bold'), cursor='hand2')
        v_jump.pack(side='right')
        v_jump.bind('<Button-1>', lambda e: self._switch_tab('voice'))
        Label(
            t1, textvariable=self._quick_voice_var, bg=THEME['input_bg'], fg=THEME['text'],
            font=(UI_FONT, 9, 'bold'), anchor='w',
        ).pack(fill='x', pady=(4, 0))

        # Tile 2: Quick Translation Style
        t2_out = Frame(tiles, bg=THEME['border'], padx=1, pady=1)
        t2_out.grid(row=0, column=1, sticky='nsew', padx=3)
        t2 = Frame(t2_out, bg=THEME['input_bg'], padx=10, pady=8)
        t2.pack(fill='both', expand=True)
        t2_hd = Frame(t2, bg=THEME['input_bg'])
        t2_hd.pack(fill='x')
        Label(t2_hd, textvariable=self._quick_tr_var, bg=THEME['input_bg'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left')
        tr_jump = Label(t2_hd, text='Bộ dịch →', bg=THEME['input_bg'], fg=THEME['cyan'], font=(UI_FONT, 8, 'bold'), cursor='hand2')
        tr_jump.pack(side='right')
        tr_jump.bind('<Button-1>', lambda e: (self._switch_tab('ai'), self._select_ai_subtab('translate')))
        self._quick_style_keys = list(TRANSLATION_STYLES.keys())
        self._quick_style_combo = ttk.Combobox(
            t2, values=[TRANSLATION_STYLES[k][0] for k in self._quick_style_keys],
            state='readonly', font=(UI_FONT, 8), style='Voice.TCombobox', width=14,
        )
        self._quick_style_combo.pack(fill='x', pady=(3, 0))
        self._quick_style_combo.bind('<<ComboboxSelected>>', self._on_quick_style_selected)
        self._bind_combo_no_scroll(self._quick_style_combo, lambda: self._dub_canvas)

        # Tile 3: Quick Quality Preset
        t3_out = Frame(tiles, bg=THEME['border'], padx=1, pady=1)
        t3_out.grid(row=0, column=2, sticky='nsew', padx=(6, 0))
        t3 = Frame(t3_out, bg=THEME['input_bg'], padx=10, pady=8)
        t3.pack(fill='both', expand=True)
        t3_hd = Frame(t3, bg=THEME['input_bg'])
        t3_hd.pack(fill='x')
        Label(t3_hd, text='Chế độ xử lý', bg=THEME['input_bg'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left')
        au_jump = Label(t3_hd, text='Chi tiết →', bg=THEME['input_bg'], fg=THEME['cyan'], font=(UI_FONT, 8, 'bold'), cursor='hand2')
        au_jump.pack(side='right')
        au_jump.bind('<Button-1>', lambda e: (self._switch_tab('ai'), self._select_ai_subtab('audio')))
        self._quick_preset_labels = ['Siêu tốc (~2x nhanh)', 'Cân bằng (Khuyên dùng)', 'Chất lượng cao (Studio)', 'Tùy chỉnh']
        self._quick_preset_combo = ttk.Combobox(
            t3, values=self._quick_preset_labels, state='readonly',
            font=(UI_FONT, 8), style='Voice.TCombobox', width=14,
        )
        self._quick_preset_combo.pack(fill='x', pady=(3, 0))
        self._quick_preset_combo.bind('<<ComboboxSelected>>', self._on_quick_preset_selected)
        self._bind_combo_no_scroll(self._quick_preset_combo, lambda: self._dub_canvas)

        # Prominent Glowing Primary CTA Row
        cta = Frame(hero_body, bg=THEME['card_alt'])
        cta.pack(fill='x')
        cta.columnconfigure(0, weight=4)
        cta.columnconfigure(1, weight=1)
        self.startbtn = ModernButton(
            cta, text='▶   Bắt đầu Dịch & Lồng tiếng', command=self.start,
            bg_color=THEME['accent'], hover_color=THEME['accent_hover'], fg_color='#FFFFFF',
            font=(UI_FONT, 11, 'bold'), height=44, radius=10, parent_bg=THEME['card_alt'], glow=True,
        )
        self.startbtn.grid(row=0, column=0, sticky='ew', padx=(0, 8))
        self.stopbtn = ModernButton(
            cta, text='■  Dừng', command=self.cancel, state='disabled',
            bg_color=THEME['danger'], hover_color=THEME['danger_hover'], fg_color='#FFFFFF',
            font=(UI_FONT, 10, 'bold'), width=110, height=44, radius=10, parent_bg=THEME['card_alt'],
        )
        self.stopbtn.grid(row=0, column=1, sticky='ew')

        # Card 2: Live Pipeline & Collapsible Technical Log
        def _prog_right(bar):
            self._log_toggle_btn = ModernButton(
                bar, text='Xem nhật ký ▾', command=self._toggle_log_drawer,
                width=106, height=26, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
                bg_color=THEME['input_bg'], hover_color=THEME['btn_hover'], fg_color=THEME['muted'],
                border_color=THEME['input_border'],
            )
            self._log_toggle_btn.pack(side='right')

        prog_card, prog_body = self._card(panel, 'Tiến trình xử lý', right_builder=_prog_right, pady=12)
        prog_card.grid(row=1, column=0, sticky='ew')

        bar_top = Frame(prog_body, bg=THEME['card'])
        bar_top.pack(fill='x', pady=(0, 6))
        Label(bar_top, textvariable=self.status, bg=THEME['card'], fg=THEME['text'], font=(UI_FONT, 9, 'bold')).pack(side='left')
        Label(bar_top, textvariable=self._pct_label_var, bg=THEME['card'], fg=THEME['cyan'], font=(MONO_FONT, 10, 'bold')).pack(side='right')

        self.progressbar = RoundedProgressBar(prog_body, self.progress, height=10, parent_bg=THEME['card'])
        self.progressbar.pack(fill='x', pady=(0, 10))

        self.stepper = PipelineStepper(prog_body, parent_bg=THEME['card'])
        self.stepper.pack(fill='x')

        # Collapsible Console Log Drawer (hidden by default for minimal calm, auto-opens on error!)
        self._log_drawer = Frame(prog_body, bg=THEME['card'])
        log_wrap = Frame(self._log_drawer, bg=THEME['border'], padx=1, pady=1)
        log_wrap.pack(fill='both', expand=True, pady=(10, 0))
        log_inner = Frame(log_wrap, bg=THEME['input_bg'])
        log_inner.pack(fill='both', expand=True)
        self.log = Text(
            log_inner, height=8, wrap='word', font=(MONO_FONT, 8),
            bg=THEME['input_bg'], fg='#CBD5E1', state='disabled',
            relief='flat', bd=0, padx=10, pady=6, highlightthickness=0,
        )
        self.log.tag_configure('info', foreground='#CBD5E1')
        self.log.tag_configure('video', foreground=THEME['cyan'], font=(MONO_FONT, 8, 'bold'))
        self.log.tag_configure('ok', foreground='#6EE7B7')
        self.log.tag_configure('warn', foreground='#FCD34D')
        self.log.tag_configure('err', foreground='#FCA5A5')
        log_bar = ttk.Scrollbar(log_inner, command=self.log.yview, style='Dark.Vertical.TScrollbar')
        self.log.configure(yscrollcommand=log_bar.set)
        log_bar.pack(side='right', fill='y')
        self.log.pack(side='left', fill='both', expand=True)

    # ==================== PAGE 3: PHÒNG GIỌNG NÓI (VOICE & CLONE STUDIO) ====================
    def _build_voice_page(self, parent: Frame):
        cv, panel = self._scrollable_page(parent, 'voice', padx=20, pady=14)
        self.settings_canvas = cv

        # Hero Card: Active Voice + Live Animated Audio Waveform
        def _hero_play(bar):
            self.listen_btn = ModernButton(
                bar, text='▶  Nghe thử giọng', command=lambda: self.start(preview=True),
                width=162, height=34, radius=9, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['card_alt'],
                bg_color=THEME['accent'], hover_color=THEME['accent_hover'], fg_color='#FFFFFF', glow=True,
            )
            self.listen_btn.pack(side='right')

        wave_card, wave_body = self._card(
            panel, '', '', right_builder=None, pady=14, accent_border=True,
        )
        wave_card.grid(row=0, column=0, sticky='ew', pady=(0, 12))

        wh_top = Frame(wave_body, bg=THEME['card_alt'])
        wh_top.pack(fill='x', pady=(0, 10))
        wh_left = Frame(wh_top, bg=THEME['card_alt'])
        wh_left.pack(side='left', fill='x', expand=True)
        wh_meta = Frame(wh_left, bg=THEME['card_alt'])
        wh_meta.pack(anchor='w')
        Label(wh_meta, text='GIỌNG ĐANG KÍCH HOẠT', bg=THEME['card_alt'], fg=THEME['cyan'], font=(UI_FONT, 7, 'bold')).pack(side='left')
        Label(wh_meta, textvariable=self._voice_hero_badge_var, bg=THEME['input_bg'], fg=THEME['success'],
              font=(MONO_FONT, 8, 'bold'), padx=7, pady=1).pack(side='left', padx=(8, 0))
        Label(wh_left, textvariable=self._voice_hero_title_var, bg=THEME['card_alt'], fg=THEME['text'],
              font=(UI_FONT, 13, 'bold')).pack(anchor='w', pady=(2, 0))
        wh_right = Frame(wh_top, bg=THEME['card_alt'])
        wh_right.pack(side='right')
        _hero_play(wh_right)

        wave_box = Frame(wave_body, bg=THEME['border'], padx=1, pady=1)
        wave_box.pack(fill='x')
        wave_in = Frame(wave_box, bg=THEME['input_bg'], padx=10, pady=6)
        wave_in.pack(fill='x')
        self._wave_canvas = VoiceWaveCanvas(wave_in, height=52, parent_bg=THEME['input_bg'])
        self._wave_canvas.pack(fill='x')

        # Card 2: TTS Engine Selector + Spacious Voice Controls + Clone Library
        cfg_card, cfg_body = self._card(
            panel,
            'Công cụ Lồng tiếng & Hồ sơ Giọng mẫu',
            'Chọn Clone giọng Offline (VieNeu 48kHz) hoặc các bộ giọng Việt có sẵn · Tự lưu cục bộ',
            pady=14,
        )
        cfg_card.grid(row=1, column=0, sticky='ew')

        tts_row = Frame(cfg_body, bg=THEME['card'])
        tts_row.pack(fill='x', pady=(0, 12))
        for idx, prov_key in enumerate(TTS_PROVIDERS):
            tts_row.columnconfigure(idx, weight=1, uniform='ttsp')
            btn = ModernButton(
                tts_row, text=TTS_PROVIDER_LABELS[prov_key],
                command=lambda k=prov_key: self._select_tts_provider(k),
                width=92, height=34, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 6, 0))
            self._tts_pills[prov_key] = btn

        # Spacious 3-column selector row (NEVER clips Turbo 48k / Nano Nhanh!)
        row = Frame(cfg_body, bg=THEME['card'])
        row.pack(fill='x', pady=(0, 8))
        row.columnconfigure(0, weight=5)
        row.columnconfigure(1, weight=3)
        row.columnconfigure(2, weight=2)
        Label(row, text='Giọng đọc', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8, 'bold')).grid(
            row=0, column=0, sticky='w', padx=(0, 8), pady=(0, 4))
        Label(row, textvariable=self._speaker_hdr_var, bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8, 'bold')).grid(
            row=0, column=1, sticky='w', padx=(0, 8), pady=(0, 4))
        Label(row, text='Tốc độ', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8, 'bold')).grid(
            row=0, column=2, sticky='w', pady=(0, 4))

        self.voice_menu = ttk.Combobox(row, values=[v.label for v in VOICES], state='readonly',
                                       width=24, font=(UI_FONT, 9), style='Voice.TCombobox')
        self.voice_menu.grid(row=1, column=0, sticky='ew', padx=(0, 8))
        self.speaker_menu = ttk.Combobox(row, width=14, height=12, state='readonly',
                                         font=(UI_FONT, 9), style='Voice.TCombobox')
        self.speaker_menu.grid(row=1, column=1, sticky='ew', padx=(0, 8))
        self.speed_menu = ttk.Combobox(row, values=[f'{s:g}x' for s in VOICE_SPEEDS], width=8, state='readonly',
                                       font=(UI_FONT, 9), style='Voice.TCombobox')
        self.speed_menu.grid(row=1, column=2, sticky='ew')

        for menu in (self.voice_menu, self.speaker_menu, self.speed_menu):
            self._bind_combo_no_scroll(menu, lambda: self.settings_canvas)

        # API Key Row (FPT / Viettel)
        self._tts_apikey_row = Frame(cfg_body, bg=THEME['card'])
        Label(self._tts_apikey_row, textvariable=self._tts_key_label_var, bg=THEME['card'], fg=THEME['muted'],
              font=(UI_FONT, 8, 'bold')).pack(side='left', padx=(0, 8))
        tts_key_wrap, self._tts_apikey_entry = self._styled_entry(self._tts_apikey_row, self.tts_api_key, show='•')
        tts_key_wrap.pack(side='left', fill='x', expand=True)
        self._tts_eye_btn = ModernButton(
            self._tts_apikey_row, text='Hiện', command=self._toggle_tts_api_key_visibility,
            width=54, height=28, radius=7, font=(UI_FONT, 8), parent_bg=THEME['card'],
        )
        self._tts_eye_btn.pack(side='right', padx=(6, 0))

        # Clone Voice Action Row + Visual Profile Cards (VieNeu)
        self._clone_voice_row = Frame(cfg_body, bg=THEME['card'])
        clone_btns = Frame(self._clone_voice_row, bg=THEME['card'])
        clone_btns.pack(fill='x', pady=(4, 8))
        clone_btns.columnconfigure(0, weight=3)
        clone_btns.columnconfigure(1, weight=3)
        clone_btns.columnconfigure(2, weight=2)
        self._import_clone_btn = ModernButton(
            clone_btns, text='+ Nạp file thu âm (5–10s)', command=self._import_custom_voice,
            width=180, height=34, radius=8, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'], border_color=THEME['cyan'],
        )
        self._import_clone_btn.grid(row=0, column=0, sticky='ew', padx=(0, 8))
        self._rec_clone_btn = ModernButton(
            clone_btns, text='● Thu trực tiếp từ Micro', command=self._record_custom_voice_dialog,
            width=165, height=34, radius=8, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['success_soft'], hover_color='#065F46', fg_color='#6EE7B7', border_color=THEME['success'],
        )
        self._rec_clone_btn.grid(row=0, column=1, sticky='ew', padx=(0, 8))
        self._del_clone_btn = ModernButton(
            clone_btns, text='× Xóa giọng đã chọn', command=self._delete_selected_custom_voice,
            width=130, height=34, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
        )
        self._del_clone_btn.grid(row=0, column=2, sticky='ew')

        self._voice_cards_frame = Frame(self._clone_voice_row, bg=THEME['card'])
        self._voice_cards_frame.pack(fill='x', pady=(2, 4))

        self.voice_note = Label(cfg_body, bg=THEME['card'], fg=THEME['dim'], font=(UI_FONT, 8),
                                anchor='w', justify='left', wraplength=680)
        self.voice_note.pack(fill='x', pady=(6, 0))
        self.voice_note.bind('<Configure>', lambda e: self.voice_note.configure(wraplength=max(1, e.width - 4)))
        self.voice_menu.bind('<<ComboboxSelected>>', self._voice_changed)
        self.speaker_menu.bind('<<ComboboxSelected>>', self._speaker_or_pitch_changed)
        self.speed_menu.bind('<<ComboboxSelected>>', lambda e: (self._persist_settings(), self._sync_quick_summaries()))

    # ==================== PAGE 4: AI & XUẤT VIDEO (SMART PRESETS + 3 SUB-TABS) ====================
    def _build_ai_page(self, parent: Frame):
        cv, panel = self._scrollable_page(parent, 'ai', padx=20, pady=14)
        self._ai_canvas = cv

        # 3 One-Click Smart Preset Cards
        preset_row = Frame(panel, bg=THEME['bg'])
        preset_row.grid(row=0, column=0, sticky='ew', pady=(0, 12))
        for idx, (pkey, ptitle, pbadge, pdesc) in enumerate(SMART_PRESETS):
            preset_row.columnconfigure(idx, weight=1, uniform='preset')
            outer = Frame(preset_row, bg=THEME['border'], padx=1, pady=1, cursor='hand2')
            outer.grid(row=0, column=idx, sticky='nsew', padx=(0 if idx == 0 else 8, 0))
            inner = Frame(outer, bg=THEME['card'], padx=12, pady=10, cursor='hand2')
            inner.pack(fill='both', expand=True)
            hd = Frame(inner, bg=THEME['card'], cursor='hand2')
            hd.pack(fill='x')
            t_lbl = Label(hd, text=ptitle, bg=THEME['card'], fg=THEME['text'], font=(UI_FONT, 9, 'bold'), cursor='hand2')
            t_lbl.pack(side='left')
            b_lbl = Label(hd, text=pbadge, bg=THEME['input_bg'], fg=THEME['cyan'], font=(MONO_FONT, 7, 'bold'), padx=6, pady=1, cursor='hand2')
            b_lbl.pack(side='right')
            d_lbl = Label(inner, text=pdesc, bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8), anchor='w', justify='left', wraplength=240, cursor='hand2')
            d_lbl.pack(fill='x', pady=(4, 0))
            d_lbl.bind('<Configure>', lambda e, lbl=d_lbl: lbl.configure(wraplength=max(100, e.width - 4)))
            for w in (outer, inner, hd, t_lbl, b_lbl, d_lbl):
                w.bind('<Button-1>', lambda e, k=pkey: self._apply_preset(k))
            self._preset_cards[pkey] = {'outer': outer, 'inner': inner, 'hd': hd, 'title': t_lbl, 'badge': b_lbl, 'desc': d_lbl}

        # Main Card with 3 Clean Segmented Sub-Tabs
        ai_card, ai_body = self._card(panel, '', '', pady=14)
        ai_card.grid(row=1, column=0, sticky='ew')

        sub_track = Frame(ai_body, bg=THEME['input_bg'], padx=4, pady=4, highlightbackground=THEME['border'], highlightthickness=1)
        sub_track.pack(fill='x', pady=(0, 14))
        for idx, (sk, slabel) in enumerate((
            ('translate', 'Bộ dịch AI & Ngữ cảnh'),
            ('audio', 'Âm thanh & Phụ đề MP4'),
            ('t2v', 'Video AI & Hậu kỳ'),
        )):
            sub_track.columnconfigure(idx, weight=1, uniform='aisub')
            btn = ModernButton(
                sub_track, text=slabel, command=lambda k=sk: self._select_ai_subtab(k),
                width=140, height=32, radius=7, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['input_bg'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 4, 0))
            self._ai_subtab_btns[sk] = btn

        self._ai_sub_container = Frame(ai_body, bg=THEME['card'])
        self._ai_sub_container.pack(fill='both', expand=True)

        # ---- SUB-TAB 1: BỘ DỊCH AI & NGỮ CẢNH ----
        tr_body = Frame(self._ai_sub_container, bg=THEME['card'])
        self._ai_subtab_frames['translate'] = tr_body

        tr_head = Frame(tr_body, bg=THEME['card'])
        tr_head.pack(fill='x', pady=(0, 8))
        Label(tr_head, text='Nhà cung cấp Bộ dịch AI (tự lưu cục bộ)', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8, 'bold')).pack(side='left')
        self.testapibtn = ModernButton(
            tr_head, text='✓ Test kết nối', command=self.test_translator,
            width=118, height=28, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['success_soft'], hover_color='#065F46', fg_color='#6EE7B7', border_color=THEME['success'],
        )
        self.testapibtn.pack(side='right')

        prov_row = Frame(tr_body, bg=THEME['card'])
        prov_row.pack(fill='x', pady=(0, 10))
        for idx, prov_key in enumerate(TRANSLATOR_PROVIDERS):
            prov_row.columnconfigure(idx, weight=1, uniform='trp')
            btn = ModernButton(
                prov_row, text=TRANSLATOR_LABELS[prov_key],
                command=lambda k=prov_key: self._select_provider(k),
                width=120, height=34, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 6, 0))
            self._provider_pills[prov_key] = btn

        Label(tr_body, text='Phong cách dịch & Xưng hô', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8, 'bold')).pack(anchor='w', pady=(0, 5))
        style_pills_wrap = Frame(tr_body, bg=THEME['card'])
        style_pills_wrap.pack(fill='x', pady=(0, 10))
        for idx, (s_key, (s_label, _)) in enumerate(TRANSLATION_STYLES.items()):
            style_pills_wrap.columnconfigure(idx, weight=1, uniform='trs')
            btn = ModernButton(
                style_pills_wrap, text=s_label,
                command=lambda k=s_key: self._select_style(k),
                width=100, height=30, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 6, 0))
            self._style_pills[s_key] = btn

        self._trans_fields_frame = Frame(tr_body, bg=THEME['card'])
        self._trans_fields_frame.pack(fill='x')

        self._model_url_row = Frame(self._trans_fields_frame, bg=THEME['card'])
        self._model_url_row.pack(fill='x', pady=(0, 8))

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
            values=list_series_names(), width=18, font=(UI_FONT, 9), style='Voice.TCombobox',
        )
        self.series_combo.pack(side='left')
        self.series_combo.bind('<<ComboboxSelected>>', lambda e: self._persist_settings())
        self._bind_combo_no_scroll(self.series_combo, lambda: self._ai_canvas)
        self._series_del_btn = ModernButton(
            self._context_row, text='×', command=self._clear_or_delete_series,
            width=26, height=28, radius=6, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['card'],
        )
        self._series_del_btn.pack(side='left', padx=(4, 10))
        Label(self._context_row, text='Ghi chú', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 5))
        ctx_wrap, self._context_entry = self._styled_entry(self._context_row, self.translator_context)
        ctx_wrap.pack(side='left', fill='x', expand=True)

        self._translator_hint_label = Label(
            tr_body, textvariable=self._translator_hint_var,
            bg=THEME['card'], fg=THEME['dim'], font=(UI_FONT, 8), anchor='w', justify='left', wraplength=660,
        )
        self._translator_hint_label.pack(fill='x', pady=(6, 10))
        self._translator_hint_label.bind(
            '<Configure>',
            lambda e: self._translator_hint_label.configure(wraplength=max(1, e.width - 4)),
        )

        Frame(tr_body, bg=THEME['border'], height=1).pack(fill='x', pady=(2, 8))
        self._toggle_row(tr_body, 'Cho AI xem hình ảnh video', 'Gemini nhìn nhân vật & chữ Trung in trên hình để xưng hô chuẩn', self.translator_vision, active_color=THEME['cyan'])
        self._toggle_row(tr_body, 'Tự rà soát & chuẩn hóa bản dịch', 'Đọc lại toàn bài để chỉnh xưng hô & câu sượng', self.translator_proofread, active_color=THEME['success'])
        self._toggle_row(tr_body, 'Xem & sửa phụ đề trước khi lồng tiếng', 'Tạm dừng mở bảng song ngữ trước khi đọc và xuất video', self.review_subtitles, active_color=THEME['warning'])

        # ---- SUB-TAB 2: ÂM THANH & PHỤ ĐỀ MP4 ----
        au_body = Frame(self._ai_sub_container, bg=THEME['card'])
        self._ai_subtab_frames['audio'] = au_body

        Label(au_body, text='Mô hình nhận diện giọng nói (Whisper CPU)', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8, 'bold')).pack(anchor='w', pady=(0, 6))
        pill_row = Frame(au_body, bg=THEME['card'])
        pill_row.pack(fill='x', pady=(0, 12))
        for idx, (val, caption) in enumerate((('tiny', 'Nhanh'), ('base', 'Cân bằng'), ('small', 'Chuẩn'), ('medium', 'Cao'))):
            pill_row.columnconfigure(idx, weight=1, uniform='whp')
            btn = ModernButton(
                pill_row, text=f'{caption}\n{val}', command=lambda v=val: self.whisper.set(v),
                width=80, height=38, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 6, 0))
            self._whisper_pills[val] = btn

        Label(au_body, text='Tách nhạc nền gốc', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8, 'bold')).pack(anchor='w', pady=(0, 5))
        music_pill_row = Frame(au_body, bg=THEME['card'])
        music_pill_row.pack(fill='x', pady=(0, 10))
        for idx, m_key in enumerate(MUSIC_MODES):
            music_pill_row.columnconfigure(idx, weight=1, uniform='mmp')
            btn = ModernButton(
                music_pill_row, text=MUSIC_MODE_LABELS[m_key],
                command=lambda k=m_key: self._select_music_mode(k),
                width=90, height=32, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 6, 0))
            self._music_pills[m_key] = btn

        sliders = Frame(au_body, bg=THEME['card'])
        sliders.pack(fill='x', pady=(0, 10))
        sliders.columnconfigure(0, weight=1, uniform='sld')
        sliders.columnconfigure(1, weight=1, uniform='sld')

        s1 = Frame(sliders, bg=THEME['card'])
        s1.grid(row=0, column=0, sticky='ew', padx=(0, 10))
        music_head = Frame(s1, bg=THEME['card'])
        music_head.pack(fill='x')
        Label(music_head, text='Âm lượng nhạc nền', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left')
        Label(music_head, textvariable=self._music_pct_var, bg=THEME['card'], fg=THEME['cyan'], font=(MONO_FONT, 9, 'bold')).pack(side='right')
        ModernSlider(s1, self.music, from_=0, to=100, integer=False, height=22, parent_bg=THEME['card']).pack(fill='x', pady=(2, 0))

        s2 = Frame(sliders, bg=THEME['card'])
        s2.grid(row=0, column=1, sticky='ew', padx=(10, 0))
        mask_head = Frame(s2, bg=THEME['card'])
        mask_head.pack(fill='x')
        Label(mask_head, text='Che dải đen phụ đề gốc phía dưới', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left')
        Label(mask_head, textvariable=self._mask_pct_var, bg=THEME['card'], fg=THEME['warning'], font=(MONO_FONT, 9, 'bold')).pack(side='right')
        ModernSlider(s2, self.mask, from_=0, to=40, integer=True, height=22, accent=THEME['warning'], parent_bg=THEME['card']).pack(fill='x', pady=(2, 0))

        Frame(au_body, bg=THEME['border'], height=1).pack(fill='x', pady=(4, 8))
        self._toggle_row(au_body, 'Gắn phụ đề tiếng Việt cứng', 'Tự căn cỡ chữ chuẩn cho khung dọc (9:16) & ngang (16:9)', self.burn, active_color=THEME['accent'])
        self._toggle_row(au_body, 'Giữ độ phân giải gốc (tối đa 1080p)', 'Không ép phóng to video 720p · Tự dùng GPU phần cứng nếu có', self.keep_resolution, active_color=THEME['success'])
        self._toggle_row(au_body, 'Xuất thêm bản sạch (không phụ đề)', 'Tắt đi để render nhanh gấp đôi và tiết kiệm dung lượng ổ đĩa', self.export_clean, active_color=THEME['accent'])

        # ---- SUB-TAB 3: VIDEO AI & HẬU KỲ (TEXT -> VIDEO) ----
        t2v_cfg = Frame(self._ai_sub_container, bg=THEME['card'])
        self._ai_subtab_frames['t2v'] = t2v_cfg

        Label(
            t2v_cfg, text='Nhà cung cấp Video API (tùy chọn nếu bạn tạo clip 0đ trên muse.ai / Flow)',
            bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8, 'bold'),
        ).pack(anchor='w', pady=(0, 6))
        t2v_prov_row = Frame(t2v_cfg, bg=THEME['card'])
        t2v_prov_row.pack(fill='x', pady=(0, 10))
        for idx, p_key in enumerate(T2V_PROVIDERS):
            t2v_prov_row.columnconfigure(idx, weight=1, uniform='t2vp')
            btn = ModernButton(
                t2v_prov_row, text=T2V_PROVIDER_LABELS[p_key],
                command=lambda k=p_key: self._select_t2v_provider(k),
                width=160, height=34, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            )
            btn.grid(row=0, column=idx, sticky='ew', padx=(0 if idx == 0 else 6, 0))
            self._t2v_provider_pills[p_key] = btn

        cred_row = Frame(t2v_cfg, bg=THEME['card'])
        cred_row.pack(fill='x', pady=(0, 10))
        Label(cred_row, text='Model', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 6))
        m_wrap, _ = self._styled_entry(cred_row, self.t2v_model)
        m_wrap.pack(side='left', fill='x', expand=True, padx=(0, 10))
        Label(cred_row, text='API Key', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 6))
        k_wrap, self._t2v_key_entry = self._styled_entry(cred_row, self.t2v_api_key, show='•')
        k_wrap.pack(side='left', fill='x', expand=True)
        self._t2v_eye_btn = ModernButton(
            cred_row, text='Hiện', command=self._toggle_t2v_key_visibility,
            width=50, height=28, radius=7, font=(UI_FONT, 8), parent_bg=THEME['card'],
        )
        self._t2v_eye_btn.pack(side='left', padx=(6, 0))

        spec_grid = Frame(t2v_cfg, bg=THEME['card'])
        spec_grid.pack(fill='x', pady=(0, 10))
        for ci in range(4):
            spec_grid.columnconfigure(ci, weight=1, uniform='t2vsp')

        for ci, (lbl, var, vals, attr) in enumerate((
            ('Tỷ lệ khung', self.t2v_ratio, list(T2V_ASPECT_RATIOS), 't2v_ratio_combo'),
            ('Thời lượng / cảnh', self.t2v_duration, [f'{d}s' for d in T2V_DURATIONS], 't2v_dur_combo'),
            ('Độ phân giải', self.t2v_resolution, list(T2V_RESOLUTIONS), 't2v_res_combo'),
            ('Âm thanh gốc clip', self.t2v_orig_vol, ['0%', '15%', '25%', '40%', '60%', '100%'], 't2v_vol_combo'),
        )):
            col = Frame(spec_grid, bg=THEME['card'])
            col.grid(row=0, column=ci, sticky='ew', padx=(0 if ci == 0 else 8, 0))
            Label(col, text=lbl, bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(anchor='w', pady=(0, 3))
            cb = ttk.Combobox(col, textvariable=var, values=vals, width=9, state='readonly', font=(UI_FONT, 9), style='Voice.TCombobox')
            cb.pack(fill='x')
            cb.bind('<<ComboboxSelected>>', lambda e: (self._t2v_persist_settings(), self._sync_quick_summaries()))
            self._bind_combo_no_scroll(cb, lambda: self._ai_canvas)
            setattr(self, attr, cb)

        Frame(t2v_cfg, bg=THEME['border'], height=1).pack(fill='x', pady=(2, 8))
        self._toggle_row(t2v_cfg, 'Tự động ghép sau khi tạo API', 'Tự ghép các cảnh thành video hoàn chỉnh ngay khi sinh xong', self.t2v_auto_merge, active_color=THEME['success'])
        self._toggle_row(t2v_cfg, 'Lồng tiếng Việt theo lời dẫn', 'Tự động đọc lời dẫn Tiếng Việt của từng cảnh bằng giọng đã chọn', self.t2v_add_narration, active_color=THEME['cyan'])
        self._toggle_row(t2v_cfg, 'Gắn phụ đề Tiếng Việt khi ghép MP4', 'Tự động tạo SRT và gắn phụ đề sắc nét vào video ghép', self.t2v_burn_sub, active_color=THEME['warning'])

        self._select_ai_subtab('translate')

    # ==================== PAGE 5: THƯ VIỆN & HỆ THỐNG ====================
    def _build_library_page(self, parent: Frame):
        cv, panel = self._scrollable_page(parent, 'library', padx=20, pady=14)
        self._library_canvas = cv

        # Card 1: Version & Quick Update Hero
        def _upd_action(bar):
            ModernButton(
                bar, text='↻ Kiểm tra cập nhật', command=lambda: self.check_updates(manual=True),
                width=182, height=34, radius=9, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['card_alt'],
                bg_color=THEME['accent'], hover_color=THEME['accent_hover'], fg_color='#FFFFFF', glow=True,
            ).pack(side='right')

        ver_card, _ = self._card(
            panel,
            f'DoRa Studio v{APP_VERSION}',
            f'Lõi Runtime v{RUNTIME_VERSION} (VieNeu-TTS + Whisper + Demucs + FFmpeg) · Hỗ trợ bản vá nhanh 2 giây',
            right_builder=_upd_action,
            pady=13,
            accent_border=True,
        )
        ver_card.grid(row=0, column=0, sticky='ew', pady=(0, 12))

        # Card 2: Embedded History Table
        def _hist_actions(bar):
            ModernButton(
                bar, text='↻ Làm mới', command=lambda: self._refresh_embedded_history(silent=False),
                width=82, height=27, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            ).pack(side='right')

        hist_card, hist_body = self._card(
            panel,
            'Lịch sử video đã xử lý',
            'Nhấn đúp vào dòng để mở thư mục kết quả hoặc bấm Xem video bên dưới',
            right_builder=_hist_actions,
            pady=12,
        )
        hist_card.grid(row=1, column=0, sticky='ew', pady=(0, 12))

        s_row = Frame(hist_body, bg=THEME['card'])
        s_row.pack(fill='x', pady=(0, 8))
        Label(s_row, text='Tìm nhanh:', bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 6))
        sw, _ = self._styled_entry(s_row, self._history_search_var)
        sw.pack(side='left', fill='x', expand=True)

        cols = ('date', 'status', 'source', 'out')
        tree_wrap = Frame(hist_body, bg=THEME['border'], padx=1, pady=1)
        tree_wrap.pack(fill='x')
        self._history_tree = ttk.Treeview(tree_wrap, columns=cols, show='headings', height=7, style='Dark.Treeview')
        for col, caption, width, minw in zip(
            cols,
            ['Thời gian UTC', 'Trạng thái', 'Nguồn', 'Thư mục kết quả'],
            [124, 82, 194, 200],
            [95, 70, 120, 120],
        ):
            self._history_tree.heading(col, text=caption)
            self._history_tree.column(col, width=width, minwidth=minw, stretch=True)
        h_bar = ttk.Scrollbar(tree_wrap, command=self._history_tree.yview, style='Dark.Vertical.TScrollbar')
        self._history_tree.configure(yscrollcommand=h_bar.set)
        h_bar.pack(side='right', fill='y')
        self._history_tree.pack(side='left', fill='both', expand=True)
        self._history_tree.bind('<Double-1>', lambda e: self._open_selected_history_folder())

        h_btns = Frame(hist_body, bg=THEME['card'])
        h_btns.pack(fill='x', pady=(8, 0))
        ModernButton(
            h_btns, text='▶ Xem video đã chọn', command=self._play_selected_history_video,
            width=148, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'], border_color=THEME['cyan'],
        ).pack(side='right')
        ModernButton(
            h_btns, text='Mở thư mục', command=self._open_selected_history_folder,
            width=102, height=30, radius=8, font=(UI_FONT, 8), parent_bg=THEME['card'],
        ).pack(side='right', padx=(0, 8))

        # Card 3: Storage Paths, Cookies & Hardware Acceleration
        path_card, path_body = self._card(
            panel,
            'Thư mục lưu trữ, Cookies & Hiệu năng',
            'Cấu hình, giọng mẫu & API key lưu hoàn toàn cục bộ tại %LOCALAPPDATA%\\DoRaStudio\\',
            pady=12,
        )
        path_card.grid(row=2, column=0, sticky='ew')

        for lbl_txt, var, pick_cmd in (
            ('Thư mục xuất video (Dịch & Lồng tiếng)', self.output, self.pick_out),
            ('Thư mục xuất dự án (Text → Video AI)', self.t2v_output, self._t2v_pick_output),
            ('Tệp Cookies yt-dlp (tùy chọn, nếu tải video cần đăng nhập)', self.cookies, self.pick_cookies),
        ):
            Label(path_body, text=lbl_txt, bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(anchor='w', pady=(0, 3))
            r = Frame(path_body, bg=THEME['card'])
            r.pack(fill='x', pady=(0, 8))
            ew, _ = self._styled_entry(r, var)
            ew.pack(side='left', fill='x', expand=True)
            ModernButton(
                r, text='Chọn', command=pick_cmd,
                width=66, height=29, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            ).pack(side='right', padx=(8, 0))

        Frame(path_body, bg=THEME['border'], height=1).pack(fill='x', pady=(2, 8))
        self._toggle_row(
            path_body,
            'Tự động dùng GPU phần cứng khi xuất MP4',
            'Ưu tiên NVENC (NVIDIA) / QuickSync (Intel) / AMF (AMD), tự lùi về CPU nếu không hỗ trợ',
            self.hw_encode, active_color=THEME['success'],
        )

        data_row = Frame(path_body, bg=THEME['card'])
        data_row.pack(fill='x', pady=(8, 0))
        Label(
            data_row, text=f'Thư mục dữ liệu & mô hình: {DATA}',
            bg=THEME['card'], fg=THEME['dim'], font=(MONO_FONT, 8), anchor='w',
        ).pack(side='left', fill='x', expand=True)
        ModernButton(
            data_row, text='Mở thư mục dữ liệu', command=self._open_data_dir,
            width=136, height=28, radius=7, font=(UI_FONT, 8), parent_bg=THEME['card'],
        ).pack(side='right')

    # ==================== SIDEBAR & STUDIO SYNCHRONIZATION HELPERS ====================
    def _toggle_log_drawer(self, *, force_open: bool | None = None):
        next_open = (not self._log_open) if force_open is None else bool(force_open)
        if next_open == self._log_open:
            return
        self._log_open = next_open
        if next_open:
            self._log_drawer.pack(fill='both', expand=True)
            self._log_toggle_btn.configure(text='Thu gọn nhật ký ▴')
        else:
            self._log_drawer.pack_forget()
            self._log_toggle_btn.configure(text='Xem nhật ký ▾')

    def _select_ai_subtab(self, sub_key: str):
        if sub_key not in self._ai_subtab_frames:
            return
        self._active_ai_subtab = sub_key
        for k, btn in self._ai_subtab_btns.items():
            if k == sub_key:
                btn.configure(
                    bg_color=THEME['accent_soft'], hover_color='#1E3A8A',
                    fg_color=THEME['cyan'], border_color=THEME['cyan'],
                )
            else:
                btn.configure(
                    bg_color=THEME['input_bg'], hover_color=THEME['btn'],
                    fg_color=THEME['muted'], border_color=THEME['input_bg'],
                )
        for k, frame in self._ai_subtab_frames.items():
            if k == sub_key:
                if not frame.winfo_ismapped():
                    frame.pack(fill='both', expand=True)
            else:
                frame.pack_forget()

    def _detect_active_preset(self) -> str:
        w = self.whisper.get()
        m = self.music_mode.get()
        rev = bool(self.review_subtitles.get())
        if w in ('tiny', 'base') and m in ('fast', 'off') and not rev:
            return 'fast'
        if w == 'small' and m == 'demucs' and not rev:
            return 'balanced'
        if w == 'medium' and m == 'demucs':
            return 'max'
        return 'custom'

    def _apply_preset(self, preset_key: str):
        if preset_key == 'fast':
            self.whisper.set('base')
            self._select_music_mode('fast')
            self.keep_resolution.set(True)
            self.export_clean.set(False)
            self.review_subtitles.set(False)
            msg = 'Đã áp dụng chế độ Siêu tốc (Whisper base · Tách nhạc nhanh 2s).'
        elif preset_key == 'balanced':
            self.whisper.set('small')
            self._select_music_mode('demucs')
            self.translator_vision.set(True)
            self.translator_proofread.set(True)
            self.keep_resolution.set(True)
            self.review_subtitles.set(False)
            msg = 'Đã áp dụng chế độ Cân bằng (Whisper small · Demucs · Dịch & Rà soát).'
        elif preset_key == 'max':
            self.whisper.set('medium')
            self._select_music_mode('demucs')
            self.translator_vision.set(True)
            self.translator_proofread.set(True)
            self.review_subtitles.set(True)
            msg = 'Đã áp dụng chế độ Chất lượng Studio (Whisper medium · Duyệt phụ đề).'
        else:
            return
        self._persist_settings()
        self._sync_preset_indicators()
        self._sync_quick_summaries()
        self.status.set(msg)

    def _sync_preset_indicators(self):
        active = self._detect_active_preset()
        for key, widgets in getattr(self, '_preset_cards', {}).items():
            is_on = (key == active)
            bg = THEME['accent_soft'] if is_on else THEME['card']
            border = THEME['cyan'] if is_on else THEME['border']
            try:
                widgets['outer'].configure(bg=border)
                widgets['inner'].configure(bg=bg)
                widgets['hd'].configure(bg=bg)
                widgets['title'].configure(bg=bg, fg=THEME['cyan'] if is_on else THEME['text'])
                widgets['desc'].configure(bg=bg)
                widgets['badge'].configure(bg=THEME['accent'] if is_on else THEME['input_bg'],
                                           fg='#FFFFFF' if is_on else THEME['cyan'])
            except TclError:
                pass
        if hasattr(self, '_quick_preset_combo'):
            idx_map = {'fast': 0, 'balanced': 1, 'max': 2, 'custom': 3}
            try:
                self._quick_preset_combo.current(idx_map.get(active, 3))
            except TclError:
                pass

    def _on_quick_style_selected(self, _=None):
        idx = self._quick_style_combo.current()
        if 0 <= idx < len(self._quick_style_keys):
            self._select_style(self._quick_style_keys[idx])

    def _on_quick_preset_selected(self, _=None):
        idx = self._quick_preset_combo.current()
        keys = ('fast', 'balanced', 'max')
        if 0 <= idx < len(keys):
            self._apply_preset(keys[idx])

    def _sync_quick_summaries(self):
        # Sync Active Voice summary on Dub page + Voice Hero card
        prov = getattr(self, '_active_tts_provider', 'piper')
        prov_label = TTS_PROVIDER_LABELS.get(prov, prov)
        voice_label = ''
        sub_label = ''
        try:
            if hasattr(self, 'voice_menu'):
                voice_label = self.voice_menu.get()
            if hasattr(self, 'speaker_menu'):
                sub_val = self.speaker_menu.get()
                if sub_val and sub_val != '—':
                    sub_label = sub_val
        except TclError:
            pass
        short_v = voice_label or prov_label
        if len(short_v) > 26:
            short_v = short_v[:25] + '…'
        if hasattr(self, '_quick_voice_var'):
            self._quick_voice_var.set(f'{short_v}' + (f' · {sub_label}' if sub_label and prov == 'vieneu' else ''))
        if hasattr(self, '_voice_hero_title_var'):
            self._voice_hero_title_var.set(voice_label or prov_label)
        if hasattr(self, '_voice_hero_badge_var'):
            badge_map = {
                'vieneu': f'Offline · {sub_label or "48kHz"}',
                'edge': 'Online Neural · Free',
                'piper': 'Offline CPU · 67 giọng',
                'fpt': 'FPT.AI API',
                'viettel': 'Viettel AI API',
            }
            self._voice_hero_badge_var.set(badge_map.get(prov, prov_label))

        # Sync Translator summary + Quick Style Combobox
        tr_prov = getattr(self, '_active_provider', 'gemini')
        if hasattr(self, '_quick_tr_var'):
            self._quick_tr_var.set(f'Dịch: {TRANSLATOR_LABELS.get(tr_prov, tr_prov)}')
        if hasattr(self, '_quick_style_combo'):
            cur_s = self.translator_style.get()
            if cur_s in getattr(self, '_quick_style_keys', ()):
                try:
                    self._quick_style_combo.current(self._quick_style_keys.index(cur_s))
                except TclError:
                    pass

        # Sync T2V summary chip
        if hasattr(self, '_t2v_summary_var'):
            nar = 'Lồng Việt' if self.t2v_add_narration.get() else 'Không lồng'
            sub = ' + Phụ đề' if self.t2v_burn_sub.get() else ''
            self._t2v_summary_var.set(
                f'Hậu kỳ: {self.t2v_ratio.get()} · {self.t2v_resolution.get()} · {nar}{sub} · Âm gốc {self.t2v_orig_vol.get()} →'
            )

    def _render_voice_profile_cards(self):
        if not hasattr(self, '_voice_cards_frame'):
            return
        for child in self._voice_cards_frame.winfo_children():
            child.destroy()
        if getattr(self, '_active_tts_provider', '') != 'vieneu':
            return
        choices = getattr(self, '_vieneu_choices', [])
        cur_idx = self.voice_menu.current() if hasattr(self, 'voice_menu') else 0
        if not choices:
            return
        Label(
            self._voice_cards_frame, text='Chọn nhanh hồ sơ giọng VieNeu:',
            bg=THEME['card'], fg=THEME['muted'], font=(UI_FONT, 8),
        ).pack(anchor='w', pady=(0, 5))
        grid = Frame(self._voice_cards_frame, bg=THEME['card'])
        grid.pack(fill='x')
        cols = 3
        for ci in range(cols):
            grid.columnconfigure(ci, weight=1, uniform='vcard')
        for idx, (code, label) in enumerate(choices[:9]):
            is_sel = (idx == cur_idx)
            is_custom = code.startswith(CUSTOM_VOICE_PREFIX)
            bdr = THEME['cyan'] if is_sel else (THEME['violet'] if is_custom else THEME['border'])
            bg = THEME['accent_soft'] if is_sel else THEME['input_bg']
            card = Frame(grid, bg=bdr, padx=1, pady=1, cursor='hand2')
            card.grid(row=idx // cols, column=idx % cols, sticky='nsew',
                      padx=(0 if idx % cols == 0 else 6, 0), pady=(0, 6))
            box = Frame(card, bg=bg, padx=9, pady=7, cursor='hand2')
            box.pack(fill='both', expand=True)
            name_lbl = Label(
                box, text=label, bg=bg, fg=THEME['cyan'] if is_sel else THEME['text'],
                font=(UI_FONT, 8, 'bold'), anchor='w', cursor='hand2',
            )
            name_lbl.pack(fill='x')
            sub_txt = 'Mẫu cá nhân · Đang chọn' if (is_custom and is_sel) else (
                'Mẫu cá nhân · Offline' if is_custom else ('Đang chọn' if is_sel else 'Mẫu có sẵn · 48kHz')
            )
            sub_lbl = Label(
                box, text=sub_txt, bg=bg, fg=THEME['success'] if is_custom else THEME['dim'],
                font=(UI_FONT, 7), anchor='w', cursor='hand2',
            )
            sub_lbl.pack(fill='x', pady=(2, 0))

            def _pick_idx(_e=None, i=idx):
                if getattr(self, '_busy', False):
                    return
                self.voice_menu.current(i)
                self._voice_changed()

            for w in (card, box, name_lbl, sub_lbl):
                w.bind('<Button-1>', _pick_idx)

    def _sync_rail_dock(self):
        dot = getattr(self, '_rail_dot', None)
        if not isinstance(dot, Canvas):
            return
        try:
            dub_busy = bool(getattr(self, '_busy', False))
            t2v_busy = bool(getattr(self, '_t2v_busy', False))
            active_busy = dub_busy or t2v_busy
            dot.delete('all')
            dot.create_oval(1, 1, 9, 9, fill=THEME['cyan'] if active_busy else THEME['success'], outline='')
            if dub_busy:
                pct = max(0.0, min(100.0, float(self.progress.get())))
                self._rail_prog_var.set(pct)
                self._rail_title_var.set('Đang xử lý video…')
                self._rail_pct_var.set(f'{int(round(pct))}%')
                st = self.status.get().strip()
                self._rail_desc_var.set(st[:48] + ('…' if len(st) > 48 else ''))
                if not self._rail_prog_wrap.winfo_ismapped():
                    self._rail_prog_wrap.pack(fill='x')
            elif t2v_busy:
                pct = max(0.0, min(100.0, float(self.t2v_progress.get())))
                self._rail_prog_var.set(pct)
                self._rail_title_var.set('Đang chạy Text→Video…')
                self._rail_pct_var.set(f'{int(round(pct))}%')
                st = self.t2v_status_var.get().strip()
                self._rail_desc_var.set(st[:48] + ('…' if len(st) > 48 else ''))
                if not self._rail_prog_wrap.winfo_ismapped():
                    self._rail_prog_wrap.pack(fill='x')
            else:
                self._rail_prog_var.set(0.0)
                self._rail_title_var.set('Hệ thống sẵn sàng')
                self._rail_pct_var.set('')
                gpu_txt = 'GPU Tự động' if self.hw_encode.get() else 'CPU'
                self._rail_desc_var.set(f'Lưu cục bộ · {gpu_txt}')
                if self._rail_prog_wrap.winfo_ismapped():
                    self._rail_prog_wrap.pack_forget()
        except TclError:
            pass

    def _cancel_active_job(self):
        if getattr(self, '_busy', False):
            self.cancel()
        elif getattr(self, '_t2v_busy', False):
            self.t2v_cancel()

    def _open_data_dir(self):
        try:
            DATA.mkdir(parents=True, exist_ok=True)
            open_path(DATA)
        except Exception as exc:
            messagebox.showerror('Thư mục dữ liệu', str(exc), parent=self)

    def _refresh_embedded_history(self, *, silent: bool = True):
        if not hasattr(self, '_history_tree'):
            return
        try:
            with connect_history(timeout=0.1) as db:
                rows = db.execute(
                    "SELECT created, status, source, COALESCE(output,'') FROM jobs ORDER BY id DESC LIMIT 300"
                ).fetchall()
        except (sqlite3.Error, OSError) as exc:
            if not silent:
                messagebox.showerror('Lịch sử', f'Không đọc được lịch sử: {exc}', parent=self)
            return
        self._history_rows_cache = rows
        self._filter_embedded_history()

    def _filter_embedded_history(self):
        if not hasattr(self, '_history_tree'):
            return
        q = self._history_search_var.get().strip().lower()
        tree = self._history_tree
        try:
            for item in tree.get_children():
                tree.delete(item)
            for row in self._history_rows_cache:
                if q and not any(q in str(cell).lower() for cell in row):
                    continue
                tree.insert('', END, values=row)
        except TclError:
            pass

    def _selected_history_folder(self) -> Path | None:
        if not hasattr(self, '_history_tree') or not self._history_tree.selection():
            return None
        vals = self._history_tree.item(self._history_tree.selection()[0], 'values')
        if len(vals) < 4 or not vals[3]:
            return None
        p = Path(vals[3])
        return p if p.exists() else None

    def _open_selected_history_folder(self):
        folder = self._selected_history_folder()
        if not folder:
            messagebox.showinfo('Thư mục', 'Hãy chọn một dòng lịch sử có thư mục còn tồn tại.', parent=self)
            return
        open_path(folder)

    def _play_selected_history_video(self):
        folder = self._selected_history_folder()
        if not folder:
            messagebox.showinfo('Xem video', 'Hãy chọn một dòng trong danh sách lịch sử trước.', parent=self)
            return
        for name in ('video_vi_sub.mp4', 'video_vi_clean.mp4', 'final_merged.mp4'):
            if (folder / name).is_file():
                open_path(folder / name)
                return
        messagebox.showinfo('Xem video', 'Thư mục này chưa có tệp video hoàn chỉnh.', parent=self)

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
        self._sync_quick_summaries()
        self._persist_settings()

    def _select_style(self, style_key: str):
        if style_key not in TRANSLATION_STYLES:
            return
        self.translator_style.set(style_key)
        self._sync_translator_ui()
        self._sync_quick_summaries()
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
            self._sync_rail_dock()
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
        saw_err = False
        self.log.configure(state='normal')
        try:
            for line in str(text).splitlines():
                lower = line.lower()
                if line.startswith('--- Video'):
                    tag = 'video'
                elif ('lỗi' in lower and '0 lỗi' not in lower) or 'thất bại' in lower:
                    tag = 'err'
                    saw_err = True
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
        if saw_err and hasattr(self, '_toggle_log_drawer'):
            self._toggle_log_drawer(force_open=True)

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
                    color, bg = THEME['violet'], THEME['violet_soft']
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
            self._clone_voice_row.pack(fill='x', pady=(4, 4), before=self.voice_note)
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
                self._tts_apikey_row.pack(fill='x', pady=(4, 4), before=self.voice_note)
            self._update_online_voice_note()

        self._render_voice_profile_cards()
        self._sync_quick_summaries()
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
        self._sync_quick_summaries()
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
                self._render_voice_profile_cards()
            self._update_online_voice_note()
        self._sync_quick_summaries()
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
        elif isinstance(getattr(self, '_wave_canvas', None), VoiceWaveCanvas):
            self._wave_canvas.set_active(True)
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
            if isinstance(getattr(self, '_wave_canvas', None), VoiceWaveCanvas):
                self._wave_canvas.set_active(False)
            self.updatebtn.configure(state='normal')
            self.startbtn.configure(state='normal')
            self.stopbtn.configure(state='disabled')
            self.status.set('Không thể bắt đầu xử lý.')
            if isinstance(getattr(self, '_rail_dot', None), Canvas):
                self._sync_rail_dock()
            messagebox.showerror('DoRa Studio', f'Không khởi tạo được luồng xử lý. Chi tiết: {exc}')
            return
        self.status.set('Đang chuẩn bị giọng…' if preview else 'Đang xử lý…')
        if isinstance(getattr(self, '_rail_dot', None), Canvas):
            self._sync_rail_dock()

    def cancel(self):
        self.stop.set()
        self.stopbtn.configure(state='disabled')
        self.status.set('Đang dừng tác vụ…')
        if isinstance(getattr(self, '_wave_canvas', None), VoiceWaveCanvas):
            self._wave_canvas.set_active(False)
        if isinstance(getattr(self, '_rail_dot', None), Canvas):
            self._sync_rail_dock()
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
                if isinstance(getattr(self, '_wave_canvas', None), VoiceWaveCanvas):
                    self._wave_canvas.set_active(False)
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
                if isinstance(getattr(self, '_rail_dot', None), Canvas):
                    self._sync_rail_dock()
                if isinstance(getattr(self, '_history_tree', None), ttk.Treeview) and getattr(self, '_active_tab', '') == 'library':
                    self._refresh_embedded_history(silent=True)
            if 'progress' in values:
                self.progress.set(values['progress'])
            if 'done' not in values and 'status' in values and not self.stop.is_set():
                st = values['status']
                self.status.set(st)
                if hasattr(self, 'stepper'):
                    idx = _step_index_from_status(st)
                    if idx >= 0:
                        self.stepper.set_state(idx)
                if isinstance(getattr(self, '_rail_dot', None), Canvas):
                    self._sync_rail_dock()
            if 'done' not in values and 'preview_status' in values and not self.stop.is_set():
                self.status.set(values['preview_status'])
                if isinstance(getattr(self, '_rail_dot', None), Canvas):
                    self._sync_rail_dock()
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
            self.append(f'Có bản cập nhật mới v{info.new_version}. Bấm nút "★ v{info.new_version}" ở thanh bên trái để nâng cấp.')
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
        if tab_key not in NAV_PAGES:
            return
        self._active_tab = tab_key
        for key, item in self._nav_items.items():
            item.set_active(key == tab_key)
        title, sub = NAV_META[tab_key]
        self._page_title_var.set(title)
        self._page_sub_var.set(sub)
        for key, frame in self._page_frames.items():
            if key == tab_key:
                if not frame.winfo_ismapped():
                    frame.pack(fill='both', expand=True)
            else:
                frame.pack_forget()
        if tab_key == 'library':
            self._refresh_embedded_history(silent=True)
        elif tab_key == 'voice':
            self._render_voice_profile_cards()
        self._sync_quick_summaries()

    def _toggle_t2v_consistency(self):
        self._t2v_cons_open = not self._t2v_cons_open
        if self._t2v_cons_open:
            self._t2v_cons_body.pack(fill='x', pady=(6, 0))
            self._t2v_cons_toggle.configure(text='▾ Đồng nhất nhân vật & Tiền tố chung (Prefix · Characters)')
        else:
            self._t2v_cons_body.pack_forget()
            self._t2v_cons_toggle.configure(text='▸ Đồng nhất nhân vật & Tiền tố chung (Prefix · Characters) — bấm để chỉnh')

    def _t2v_open_project_menu(self):
        btn = getattr(self, '_t2v_proj_btn', None)
        if btn is None:
            return
        menu = Menu(
            self, tearoff=0,
            bg=THEME['card_alt'], fg=THEME['text'],
            activebackground=THEME['accent'], activeforeground='#FFFFFF',
            bd=1, relief='flat', font=(UI_FONT, 9),
        )
        menu.add_command(label='Xuất Prompt sạch (.txt) cho muse.ai', command=self.t2v_export_clean_prompts)
        menu.add_separator()
        menu.add_command(label='Nạp kịch bản (.txt)…', command=self.t2v_import_txt)
        menu.add_command(label='Xuất kịch bản (.txt)…', command=self.t2v_export_txt)
        menu.add_command(label='Tải mẫu kịch bản (.txt)…', command=self.t2v_download_sample)
        menu.add_separator()
        menu.add_command(label='Lưu dự án (.json)…', command=self.t2v_save_project)
        menu.add_command(label='Mở dự án (.json)…', command=self.t2v_load_project)
        menu.add_separator()
        menu.add_command(label='Hướng dẫn quy trình 0đ muse.ai & Flow', command=self.t2v_show_guide)
        menu.add_command(label='Xóa hết cảnh', command=self.t2v_clear_all)
        try:
            menu.tk_popup(btn.winfo_rootx(), btn.winfo_rooty() + btn.winfo_height() + 2)
        finally:
            menu.grab_release()

    def _build_t2v_tab(self, parent: Frame):
        parent.columnconfigure(0, weight=1)
        parent.rowconfigure(1, weight=1)

        # Compact Step 1 Hero Bar: YouTube/Video -> AI Storyboard
        def _t2v_cfg_chip(bar):
            chip = Label(
                bar, textvariable=self._t2v_summary_var,
                bg=THEME['input_bg'], fg=THEME['cyan'],
                font=(UI_FONT, 8, 'bold'), padx=9, pady=4,
                highlightbackground=THEME['border_strong'], highlightthickness=1, cursor='hand2',
            )
            chip.pack(side='right')
            chip.bind('<Button-1>', lambda e: (self._switch_tab('ai'), self._select_ai_subtab('t2v')))

        script_card, script_body = self._card(
            parent,
            'Bước 1 · Đọc kịch bản từ YouTube / Video → Chia cảnh AI',
            'Tự đọc phụ đề YouTube (~3s) hoặc Whisper → sinh chuỗi prompt đồng nhất nhân vật',
            right_builder=_t2v_cfg_chip,
            pady=10,
            accent_border=True,
        )
        script_card.grid(row=0, column=0, sticky='ew', pady=(0, 10))

        src_row = Frame(script_body, bg=THEME['card_alt'])
        src_row.pack(fill='x', pady=(0, 7))
        src_wrap, _ = self._styled_entry(src_row, self.t2v_source_url)
        src_wrap.pack(side='left', fill='x', expand=True)
        ModernButton(
            src_row, text='Dán', command=self._t2v_paste_url,
            width=48, height=28, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card_alt'],
            bg_color=THEME['input_bg'], hover_color=THEME['btn_hover'], border_color=THEME['input_border'],
        ).pack(side='left', padx=(6, 0))
        ModernButton(
            src_row, text='File', command=self._t2v_pick_source_file,
            width=48, height=28, radius=7, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card_alt'],
            bg_color=THEME['input_bg'], hover_color=THEME['btn_hover'], border_color=THEME['input_border'],
        ).pack(side='left', padx=(5, 0))

        opt_row = Frame(script_body, bg=THEME['card_alt'])
        opt_row.pack(fill='x')
        Label(opt_row, text='Số cảnh', bg=THEME['card_alt'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 5))
        self.t2v_count_combo = ttk.Combobox(
            opt_row, textvariable=self.t2v_scene_count, values=list(T2V_SCENE_COUNTS),
            width=9, state='readonly', font=(UI_FONT, 8), style='Voice.TCombobox',
        )
        self.t2v_count_combo.pack(side='left', padx=(0, 10))
        self.t2v_count_combo.bind('<<ComboboxSelected>>', lambda e: self._t2v_persist_settings())

        Label(opt_row, text='Phong cách', bg=THEME['card_alt'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(side='left', padx=(0, 5))
        self._t2v_style_keys = list(T2V_VISUAL_STYLES.keys())
        self._t2v_style_labels = [T2V_VISUAL_STYLES[k][0] for k in self._t2v_style_keys]
        self.t2v_style_combo = ttk.Combobox(
            opt_row, values=self._t2v_style_labels,
            width=18, state='readonly', font=(UI_FONT, 8), style='Voice.TCombobox',
        )
        cur_style_idx = self._t2v_style_keys.index(self.t2v_visual_style.get()) if self.t2v_visual_style.get() in self._t2v_style_keys else 0
        self.t2v_style_combo.current(cur_style_idx)
        self.t2v_style_combo.pack(side='left', padx=(0, 10))
        self.t2v_style_combo.bind('<<ComboboxSelected>>', self._t2v_style_changed)

        self.t2v_script_btn = ModernButton(
            opt_row, text='✦ Đọc kịch bản & Chia cảnh', command=self.t2v_read_script,
            width=206, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card_alt'],
            bg_color=THEME['accent'], hover_color=THEME['accent_hover'], fg_color='#FFFFFF', glow=True,
        )
        self.t2v_script_btn.pack(side='right')

        # Spacious Storyboard Studio Card (takes ~75% of screen height!)
        board_card, board_body = self._card(parent, '', '', pady=10)
        board_card.grid(row=1, column=0, sticky='nsew')

        # Clean Single-Row Action Toolbar (Zero 2-row clutter!)
        tb = Frame(board_body, bg=THEME['card'])
        tb.pack(fill='x', pady=(0, 8))

        self.t2v_merge_btn = ModernButton(
            tb, text='Ghép MP4', command=self.t2v_merge_now,
            bg_color=THEME['success_soft'], hover_color='#065F46', fg_color='#6EE7B7', border_color=THEME['success'],
            width=114, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
        )
        self.t2v_merge_btn.pack(side='left', padx=(0, 4))
        self.t2v_import_clips_btn = ModernButton(
            tb, text='Nạp clip', command=self.t2v_import_clips,
            bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'], border_color=THEME['cyan'],
            width=76, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
        )
        self.t2v_import_clips_btn.pack(side='left', padx=(0, 4))
        ModernButton(
            tb, text='Mở muse.ai', command=lambda: self._t2v_open_web_site('https://muse.ai', 'muse.ai'),
            width=86, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['violet_soft'], hover_color='#311B63', fg_color=THEME['violet'], border_color='#5B34A8',
        ).pack(side='left', padx=(0, 4))
        ModernButton(
            tb, text='Flow', command=lambda: self._t2v_open_web_site('https://labs.google/fx/tools/flow', 'Google Flow'),
            width=50, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            border_color=THEME['input_border'],
        ).pack(side='left', padx=(0, 4))
        self.t2v_run_btn = ModernButton(
            tb, text='▶ API (0)', command=self.t2v_run_all,
            bg_color=THEME['accent'], hover_color=THEME['accent_hover'], fg_color='#FFFFFF',
            width=82, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
        )
        self.t2v_run_btn.pack(side='left', padx=(0, 4))
        self.t2v_stop_btn = ModernButton(
            tb, text='■ Dừng', command=self.t2v_cancel, state='disabled',
            bg_color=THEME['danger'], hover_color=THEME['danger_hover'], fg_color='#FFFFFF',
            width=60, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
        )
        self.t2v_stop_btn.pack(side='left')

        # Right side: + Cảnh + Dự án ▾ popup menu (replaces 7 cluttered buttons!)
        self._t2v_proj_btn = ModernButton(
            tb, text='Dự án ▾', command=self._t2v_open_project_menu,
            width=76, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['input_bg'], hover_color=THEME['btn_hover'], border_color=THEME['border_strong'],
        )
        self._t2v_proj_btn.pack(side='right')
        ModernButton(
            tb, text='+ Cảnh', command=self.t2v_add_empty_card,
            width=64, height=30, radius=8, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card'],
            bg_color=THEME['input_bg'], hover_color=THEME['btn_hover'], border_color=THEME['input_border'],
        ).pack(side='right', padx=(0, 4))

        # Collapsible Character & Prefix Consistency Strip
        cons_wrap = Frame(board_body, bg=THEME['input_bg'], padx=10, pady=6, highlightbackground=THEME['border'], highlightthickness=1)
        cons_wrap.pack(fill='x', pady=(0, 8))
        self._t2v_cons_toggle = Label(
            cons_wrap,
            text='▸ Đồng nhất nhân vật & Tiền tố chung (Prefix · Characters) — bấm để chỉnh',
            bg=THEME['input_bg'], fg=THEME['cyan'], font=(UI_FONT, 8, 'bold'), anchor='w', cursor='hand2',
        )
        self._t2v_cons_toggle.pack(fill='x')
        self._t2v_cons_toggle.bind('<Button-1>', lambda e: self._toggle_t2v_consistency())

        self._t2v_cons_body = Frame(cons_wrap, bg=THEME['input_bg'])
        self._t2v_cons_body.columnconfigure(0, weight=2)
        self._t2v_cons_body.columnconfigure(1, weight=3)

        p_col = Frame(self._t2v_cons_body, bg=THEME['input_bg'])
        p_col.grid(row=0, column=0, sticky='nsew', padx=(0, 8))
        Label(p_col, text='Tiền tố chung (Prefix — tự ghép đầu mọi cảnh)', bg=THEME['input_bg'], fg=THEME['muted'], font=(UI_FONT, 8)).pack(anchor='w', pady=(0, 2))
        pref_wrap, _ = self._styled_entry(p_col, self.t2v_prefix)
        pref_wrap.pack(fill='x')

        c_col = Frame(self._t2v_cons_body, bg=THEME['input_bg'])
        c_col.grid(row=0, column=1, sticky='nsew')
        Label(c_col, text='Mô tả nhân vật cố định ([CHARACTERS Description])', bg=THEME['input_bg'], fg=THEME['cyan'], font=(UI_FONT, 8, 'bold')).pack(anchor='w', pady=(0, 2))
        c_wrap = Frame(c_col, bg=THEME['input_border'], padx=1, pady=1)
        c_wrap.pack(fill='x')
        self.t2v_chars_text = Text(
            c_wrap, height=2, wrap='word', font=(UI_FONT, 8),
            bg=THEME['card'], fg=THEME['text'], insertbackground=THEME['cyan'],
            relief='flat', bd=0, padx=7, pady=3, highlightthickness=0,
        )
        self.t2v_chars_text.pack(fill='x')

        # Scrollable Storyboard Cards Canvas
        cards_outer = Frame(board_body, bg=THEME['border'], padx=1, pady=1)
        cards_outer.pack(fill='both', expand=True, pady=(0, 8))
        cards_box = Frame(cards_outer, bg=THEME['bg'])
        cards_box.pack(fill='both', expand=True)
        self.t2v_cards_canvas = canvas = Canvas(cards_box, bg=THEME['bg'], bd=0, highlightthickness=0, height=220)
        c_bar = ttk.Scrollbar(cards_box, orient='vertical', command=canvas.yview, style='Dark.Vertical.TScrollbar')
        canvas.configure(yscrollcommand=c_bar.set, yscrollincrement=20)
        c_bar.pack(side='right', fill='y')
        canvas.pack(side='left', fill='both', expand=True)

        self.t2v_cards_inner = inner = Frame(canvas, bg=THEME['bg'], padx=10, pady=10)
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
        Label(st_row, textvariable=self.t2v_pct_var, bg=THEME['card'], fg=THEME['cyan'], font=(MONO_FONT, 9, 'bold')).pack(side='right')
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
            self._sync_rail_dock()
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
        total = len(self._t2v_scenes)
        ready_cnt = sum(1 for s in self._t2v_scenes if s.video_path and Path(s.video_path).is_file())
        if hasattr(self, 't2v_run_btn'):
            self.t2v_run_btn.configure(text=f'▶ API ({total})')
        if hasattr(self, 't2v_merge_btn'):
            suffix = f' ({ready_cnt}/{total})' if total else ''
            self.t2v_merge_btn.configure(text=f'Ghép MP4{suffix}')
        nav_t2v = getattr(self, '_nav_items', {}).get('t2v')
        if nav_t2v is not None:
            nav_t2v.set_badge(str(total) if total else '')

    def _t2v_render_cards(self):
        if not hasattr(self, 't2v_cards_inner'):
            return
        for child in self.t2v_cards_inner.winfo_children():
            child.destroy()
        self._t2v_card_widgets = []
        self._t2v_update_run_label()

        if not self._t2v_scenes:
            empty = Frame(self.t2v_cards_inner, bg=THEME['bg'], pady=34)
            empty.pack(fill='x')
            Label(
                empty,
                text='Chưa có cảnh nào trong bảng kịch bản',
                bg=THEME['bg'], fg=THEME['muted'], font=(UI_FONT, 11, 'bold'),
            ).pack()
            Label(
                empty,
                text='Luồng 0đ nhanh gọn: ① Dán link YouTube → "✦ Đọc kịch bản & Chia cảnh"  →  ② "Copy" dán sang muse.ai / Flow  →  ③ "Nạp clip"  →  ④ "Ghép MP4"',
                bg=THEME['bg'], fg=THEME['dim'], font=(UI_FONT, 8), wraplength=640, justify='center',
            ).pack(pady=(6, 0))
            return

        for idx, card in enumerate(self._t2v_scenes):
            border_c = THEME['success'] if card.status.startswith('✓') else (
                THEME['danger'] if card.status.startswith('✕') else (
                    THEME['cyan'] if 'Đang' in card.status else THEME['input_border']
                )
            )
            outer = Frame(self.t2v_cards_inner, bg=border_c, padx=1, pady=1)
            outer.pack(fill='x', pady=(0, 8))
            inner = Frame(outer, bg=THEME['card_alt'], padx=10, pady=8)
            inner.pack(fill='x')

            # Card header row
            hdr = Frame(inner, bg=THEME['card_alt'])
            hdr.pack(fill='x', pady=(0, 6))
            Label(hdr, text=f'{idx + 1:02d}', bg=THEME['accent_soft'], fg=THEME['cyan'],
                  font=(MONO_FONT, 8, 'bold'), padx=6, pady=2).pack(side='left', padx=(0, 6))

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
                width=24, height=24, radius=6, font=(UI_FONT, 9, 'bold'), parent_bg=THEME['card_alt'],
            ).pack(side='right', padx=(2, 0))
            play_btn = ModernButton(
                hdr, text='▶ Xem', command=lambda i=idx: self._t2v_play_card(i),
                state='normal' if has_vid else 'disabled',
                width=50, height=24, radius=6, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card_alt'],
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
                hdr, text='Clip', command=lambda i=idx: self._t2v_pick_card_clip(i),
                state='disabled' if self._t2v_busy else 'normal',
                width=44, height=24, radius=6, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card_alt'],
                bg_color=THEME['accent_soft'], hover_color='#1E3A8A', fg_color=THEME['cyan'],
            )
            clip_btn.pack(side='right', padx=(2, 0))
            ModernButton(
                hdr, text='Copy', command=lambda i=idx: self._t2v_copy_card_prompt(i),
                width=48, height=24, radius=6, font=(UI_FONT, 8, 'bold'), parent_bg=THEME['card_alt'],
                bg_color=THEME['violet_soft'], hover_color='#311B63', fg_color=THEME['violet'],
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
        if isinstance(getattr(self, '_rail_dot', None), Canvas):
            self._sync_rail_dock()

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

        gem_cfg = self._provider_configs.get('gemini', {})
        gem_key = llm_key if llm_prov == 'gemini' else str(gem_cfg.get('api_key', '')).strip()
        gem_model = llm_model if llm_prov == 'gemini' else str(gem_cfg.get('model', '')).strip()

        def job():
            try:
                log_cb = lambda m: (self._emit_t2v('log', m), self._emit_t2v('status', m))
                try:
                    title, transcript = extract_script_from_source(
                        source,
                        cookies_file=cookies_path,
                        whisper_model=whisper_model,
                        stop=self._t2v_stop,
                        log=log_cb,
                    )
                except Cancelled:
                    raise
                except Exception as extract_err:
                    if is_youtube_url(source) and gem_key:
                        log_cb(f'yt-dlp không tải được trực tiếp ({extract_err}). Chuyển sang Gemini đọc trực tiếp link YouTube…')
                        self._emit_t2v('progress', 38.0)
                        title, chars, scenes = generate_storyboard_from_youtube_gemini(
                            source,
                            scene_count=scene_count,
                            visual_style=visual_style,
                            aspect_ratio=aspect_ratio,
                            target_duration=duration,
                            llm_model=gem_model,
                            llm_api_key=gem_key,
                            stop=self._t2v_stop,
                            log=log_cb,
                        )
                    else:
                        raise
                else:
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
                        log=log_cb,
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
        if isinstance(getattr(self, '_wave_canvas', None), VoiceWaveCanvas):
            self._wave_canvas.stop()
        if isinstance(getattr(self, '_provider_configs', None), dict):
            self._persist_settings()
        if isinstance(getattr(self, '_t2v_provider_configs', None), dict):
            self._t2v_persist_settings()
        self.after_cancel(self.poll_timer)
        self.after_cancel(self.update_timer)
        self.destroy()


def main():
    use_tk = os.environ.get('DORA_UI', '').strip().lower() == 'tk' or '--tk' in sys.argv
    if not use_tk:
        try:
            sys.modules.setdefault('app', sys.modules[__name__])
            from webui import run_webui
            run_webui()
            return
        except Exception as exc:
            print(f'[DoRa Studio] WebView2 UI không khả dụng ({exc}), chuyển sang giao diện dự phòng Tkinter.', file=sys.stderr)
    _enable_windows_polish()
    App().mainloop()


if __name__ == '__main__':
    main()
