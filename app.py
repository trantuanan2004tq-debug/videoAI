from __future__ import annotations
import os, sqlite3, subprocess, sys, threading, traceback
from contextlib import closing, contextmanager
from collections import deque
from pathlib import Path
from tkinter import Tk, TclError, StringVar, BooleanVar, DoubleVar, IntVar, Text, Frame, Label, END, messagebox, filedialog, ttk
from pipeline import Config, Cancelled, DATA, extract_source, tool
from supervisor import VideoJob
from voices import VOICES, select_voice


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


def run_batch(sources, opts, stop, emit):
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
                dest = pipe.run()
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
    spec = select_voice(config.voice, config.speaker_id)
    name = spec.describe(config.speaker_id)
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
        self.title('DoRa Studio 2.0 | AI Video Translator'); self.geometry('960x760'); self.minsize(820,650)
        self.configure(bg='#f3f6fa'); self.events=UiEvents(); self.stop=threading.Event(); self.worker=None; self.last=None
        self.output=StringVar(value=str(Path.home()/'Videos'/'DoRaStudio')); self.whisper=StringVar(value='small'); self.keep=BooleanVar(value=True)
        self.burn=BooleanVar(value=True); self.export_clean=BooleanVar(value=False); self.cookies=StringVar(value='')
        self.music=DoubleVar(value=35); self.mask=IntVar(value=0); self.progress=DoubleVar(value=0); self.status=StringVar(value='Sẵn sàng')
        style=ttk.Style(self); style.theme_use('clam'); style.configure('TFrame',background='#f3f6fa'); style.configure('TLabel',background='#f3f6fa',foreground='#18324a',font=('Segoe UI',10)); style.configure('TCheckbutton',background='#f3f6fa',font=('Segoe UI',10)); style.configure('TButton',padding=7,font=('Segoe UI',10)); style.configure('Accent.TButton',background='#1467b4',foreground='white',font=('Segoe UI',11,'bold')); style.map('Accent.TButton',background=[('active','#0c508e'),('disabled','#a6b8ca')]); style.configure('Horizontal.TProgressbar',background='#1467b4')
        main=ttk.Frame(self,padding=16); main.pack(fill='both',expand=True); main.columnconfigure(0,weight=1); main.rowconfigure(6,weight=1)
        header=Frame(main,bg='#14283e',padx=16,pady=11); header.grid(row=0,column=0,sticky='ew',pady=(0,10))
        Label(header,text='DoRa Studio  /  2.0',bg='#14283e',fg='white',font=('Segoe UI',21,'bold')).pack(anchor='w'); Label(header,text='TRUNG → VIỆT   •   GIỌNG VIỆT OFFLINE   •   FULL HD   •   KHÔNG CẦN CAPCUT',bg='#14283e',fg='#adcbe6',font=('Segoe UI',10)).pack(anchor='w')
        source=ttk.Frame(main); source.grid(row=1,column=0,sticky='ew'); source.columnconfigure(0,weight=1)
        ttk.Label(source,text='Nguồn video — mỗi dòng một URL (hỗ trợ dán cả đoạn chia sẻ) hoặc đường dẫn file').grid(row=0,column=0,sticky='w'); ttk.Button(source,text='Thêm video từ máy',command=self.pick).grid(row=0,column=1,padx=(8,0))
        self.sources=Text(source,height=4,wrap='none',font=('Segoe UI',10),relief='solid',bd=1); self.sources.grid(row=1,column=0,columnspan=2,sticky='ew',pady=(3,8))
        out=ttk.Frame(main); out.grid(row=2,column=0,sticky='ew'); out.columnconfigure(1,weight=1)
        ttk.Label(out,text='Thư mục kết quả').grid(row=0,column=0,sticky='w',padx=(0,10)); ttk.Entry(out,textvariable=self.output).grid(row=0,column=1,sticky='ew'); ttk.Button(out,text='Chọn',command=self.pick_out).grid(row=0,column=2,padx=(8,0))
        ttk.Label(out,text='Cookies yt-dlp (tùy chọn)').grid(row=1,column=0,sticky='w',padx=(0,10),pady=(6,0)); ttk.Entry(out,textvariable=self.cookies).grid(row=1,column=1,sticky='ew',pady=(6,0)); ttk.Button(out,text='Chọn',command=self.pick_cookies).grid(row=1,column=2,padx=(8,0),pady=(6,0))
        opts=ttk.Frame(main); opts.grid(row=3,column=0,sticky='ew',pady=8); opts.columnconfigure(1,weight=1); opts.columnconfigure(3,weight=1); opts.columnconfigure(4,weight=1)
        ttk.Label(opts,text='Whisper CPU').grid(row=0,column=0,sticky='w'); ttk.Combobox(opts,textvariable=self.whisper,values=['tiny','base','small','medium'],state='readonly',width=10).grid(row=0,column=1,sticky='w',padx=8); ttk.Checkbutton(opts,text='Giữ nhạc nền (Demucs)',variable=self.keep).grid(row=0,column=2,columnspan=2,sticky='w'); ttk.Checkbutton(opts,text='Gắn phụ đề cứng',variable=self.burn).grid(row=0,column=4,sticky='w')
        ttk.Label(opts,text='Nhạc nền (%)').grid(row=1,column=0,sticky='w',pady=5); ttk.Spinbox(opts,from_=0,to=100,textvariable=self.music,width=8).grid(row=1,column=1,sticky='w',padx=8); ttk.Label(opts,text='Che vùng dưới (%)').grid(row=1,column=2,sticky='w'); ttk.Spinbox(opts,from_=0,to=40,textvariable=self.mask,width=8).grid(row=1,column=3,sticky='w',padx=8); ttk.Checkbutton(opts,text='Xuất thêm bản sạch',variable=self.export_clean).grid(row=1,column=4,sticky='w')
        ttk.Label(opts,text='0 = không che; vùng che cố định, không tự nhận diện chữ. Tắt "Xuất thêm bản sạch" giúp xuất nhanh hơn.').grid(row=2,column=0,columnspan=5,sticky='w')
        voice_row = ttk.Frame(opts)
        voice_row.grid(row=3, column=0, columnspan=5, sticky='ew', pady=(8, 0))
        ttk.Label(voice_row, text='Giọng đọc').pack(side='left')
        self.voice_menu = ttk.Combobox(voice_row, values=[v.label for v in VOICES], state='readonly', width=17)
        self.voice_menu.pack(side='left', padx=(10, 18))
        ttk.Label(voice_row, text='Người đọc').pack(side='left')
        self.speaker_menu = ttk.Combobox(voice_row, width=6, height=12, state='readonly')
        self.speaker_menu.pack(side='left', padx=(10, 18))
        self.listen_btn = ttk.Button(voice_row, text='Nghe thử', command=lambda: self.start(preview=True))
        self.listen_btn.pack(side='left')
        self.voice_note = ttk.Label(opts, foreground='#46617b')
        self.voice_note.grid(row=4, column=0, columnspan=5, sticky='w', pady=(4, 0))
        self.voice_menu.bind('<<ComboboxSelected>>', self._voice_changed)
        self.voice_menu.current(0)
        self._voice_changed()
        actions=ttk.Frame(main); actions.grid(row=4,column=0,sticky='ew',pady=(0,8)); self.startbtn=ttk.Button(actions,text='▶  Bắt đầu xử lý',style='Accent.TButton',command=self.start); self.startbtn.pack(side='left'); self.stopbtn=ttk.Button(actions,text='Dừng',state='disabled',command=self.cancel); self.stopbtn.pack(side='left',padx=6)
        ttk.Button(actions,text='Lịch sử',command=self.history).pack(side='right'); ttk.Button(actions,text='Xem video',command=self.preview).pack(side='right',padx=5); ttk.Button(actions,text='Mở kết quả',command=self.open_output).pack(side='right')
        progress=ttk.Frame(main); progress.grid(row=5,column=0,sticky='ew'); ttk.Progressbar(progress,variable=self.progress,maximum=100).pack(fill='x'); ttk.Label(progress,textvariable=self.status).pack(anchor='w',pady=4)
        logs=ttk.Frame(main); logs.grid(row=6,column=0,sticky='nsew'); self.log=Text(logs,height=8,wrap='word',font=('Consolas',10),bg='white',fg='#23354a',state='disabled',relief='flat',padx=8,pady=6); bar=ttk.Scrollbar(logs,command=self.log.yview); self.log.configure(yscrollcommand=bar.set); bar.pack(side='right',fill='y'); self.log.pack(side='left',fill='both',expand=True)
        ttk.Label(main,text='Lần đầu cần Internet tải mô hình. Chỉ xử lý video có quyền sử dụng; không vượt DRM/đăng nhập.').grid(row=7,column=0,sticky='w',pady=(8,0))
        self.protocol('WM_DELETE_WINDOW', self.close)
        self.poll_timer = self.after(100, self.poll)
        self.append('Sẵn sàng. Không yêu cầu API key. Mô hình sẽ được lưu trong LocalAppData/DoRaStudio/models.')
    def pick(self):
        files=filedialog.askopenfilenames(filetypes=[('Video','*.mp4 *.mkv *.mov *.avi *.webm *.flv *.m4v *.ts'),('Tất cả','*.*')]);
        if files: self.sources.insert(END, ('\n' if self.sources.get('1.0',END).strip() else '')+'\n'.join(files)+'\n')
    def pick_out(self):
        path=filedialog.askdirectory();
        if path: self.output.set(path)
    def pick_cookies(self):
        path=filedialog.askopenfilename(filetypes=[('Cookies Netscape','*.txt'),('Tất cả','*.*')])
        if path: self.cookies.set(path)
    def append(self, text):
        self.log.configure(state='normal')
        try:
            self.log.insert(END, str(text) + '\n')
            # Keep a bounded preview. Detailed diagnostics stay in the video folder.
            self.log.delete('1.0', 'end - 1501 lines')
            self.log.delete('1.0', 'end - 250000 chars')
            self.log.see(END)
        finally:
            self.log.configure(state='disabled')

    def _voice_changed(self, event=None):
        spec = VOICES[self.voice_menu.current()]
        self.speaker_menu.configure(values=[f'{n:02d}' for n in range(1, spec.speakers + 1)],
                                    state='readonly' if spec.speakers > 1 else 'disabled')
        self.speaker_menu.current(0)
        self.voice_note.configure(text=f'{spec.speakers} người đọc · {spec.note}')

    def _voice_options(self):
        index = self.voice_menu.current()
        if not 0 <= index < len(VOICES):
            raise ValueError('Hãy chọn một giọng tiếng Việt.')
        speaker = self.speaker_menu.current()
        spec = select_voice(VOICES[index].key, speaker)
        return dict(voice=spec.key, speaker_id=speaker)

    def _voice_busy(self, busy):
        self.listen_btn.configure(state='disabled' if busy else 'normal')
        self.voice_menu.configure(state='disabled' if busy else 'readonly')
        multiple = VOICES[self.voice_menu.current()].speakers > 1
        self.speaker_menu.configure(state='readonly' if multiple and not busy else 'disabled')

    def _video_options(self):
        lines = self.sources.get('1.0', END).splitlines()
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
        tool('ffmpeg')
        tool('ffprobe')
        return sources, dict(output=Path(output).expanduser(), whisper=self.whisper.get(),
                             keep_music=self.keep.get(), music_volume=music / 100, mask_percent=mask,
                             cookies_file=cookies_path, burn=bool(self.burn.get()),
                             export_clean=bool(self.export_clean.get()), **self._voice_options())

    def start(self, *, preview=False):
        if self.worker and self.worker.is_alive():
            return
        try:
            if preview:
                config = Config(source='', output=DATA, **self._voice_options())
                target, args = run_voice_preview, (config,)
            else:
                target, args = run_batch, self._video_options()
        except Exception as exc:
            messagebox.showerror('Cấu hình', str(exc))
            return
        self.stop.clear()
        self.startbtn.configure(state='disabled')
        self.stopbtn.configure(state='normal')
        self._voice_busy(True)
        if not preview:
            self.progress.set(0)
            self.last = None
        try:
            self.worker = threading.Thread(target=target, args=(*args, self.stop, self.events.put), daemon=True)
            self.worker.start()
        except (RuntimeError, OSError, MemoryError) as exc:
            self.worker = None
            self._voice_busy(False)
            self.startbtn.configure(state='normal')
            self.stopbtn.configure(state='disabled')
            self.status.set('Không thể bắt đầu xử lý.')
            messagebox.showerror('DoRa Studio', f'Không khởi tạo được luồng xử lý. Chi tiết: {exc}')
            return
        self.status.set('Đang chuẩn bị giọng…' if preview else 'Đang xử lý…')
    def cancel(self): self.stop.set(); self.stopbtn.configure(state='disabled'); self.status.set('Đang dừng…')
    def poll(self):
        try:
            values, lines = self.events.drain()
            if 'path' in values:
                self.last = Path(values['path'])
            if 'done' in values:
                self.startbtn.configure(state='normal')
                self.stopbtn.configure(state='disabled')
                self._voice_busy(False)
                self.status.set(values['done'])
                lines.append(values['done'])
            if 'progress' in values:
                self.progress.set(values['progress'])
            if 'done' not in values and 'status' in values and not self.stop.is_set():
                self.status.set(f"{self.progress.get():.0f}% · {values['status']}")
            if 'done' not in values and 'preview_status' in values and not self.stop.is_set():
                self.status.set(values['preview_status'])
            if lines:
                self.append('\n'.join(lines)[-65536:])
        except (TclError, UnicodeError):
            self.report_callback_exception(*sys.exc_info())
        finally:
            if self.winfo_exists():
                self.poll_timer = self.after(100, self.poll)

    def open_output(self):
        try:
            output = self.output.get().strip().strip('"').strip()
            if not self.last and not output:
                raise ValueError('Chưa chọn thư mục kết quả.')
            p = self.last or Path(output).expanduser()
            p.mkdir(parents=True, exist_ok=True)
            open_path(p)
        except Exception as exc: messagebox.showerror('Lỗi',str(exc))
    def preview(self):
        if not self.last: messagebox.showinfo('Xem video','Chưa có kết quả thành công trong phiên này.'); return
        try:
            target = self.last / 'video_vi_sub.mp4'
            if not target.is_file():
                target = self.last / 'video_vi_clean.mp4'
            if not target.is_file():
                raise FileNotFoundError('Không tìm thấy tệp video kết quả trong thư mục.')
            open_path(target)
        except Exception as exc: messagebox.showerror('Lỗi',str(exc))
    def history(self):
        from tkinter import Toplevel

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
        win=Toplevel(self); win.title('Lịch sử xử lý'); win.geometry('900x420'); cols=('date','status','source','out'); tree=ttk.Treeview(win,columns=cols,show='headings')
        for col,caption,width in zip(cols,['Thời gian UTC','Trạng thái','Nguồn','Kết quả'],[150,110,260,350]): tree.heading(col,text=caption); tree.column(col,width=width)
        for row in rows:
            tree.insert('', END, values=row)
        def open_selected(event=None):
            if tree.selection():
                p=tree.item(tree.selection()[0],'values')[3]
                if p and Path(p).exists(): open_path(Path(p))
        tree.bind('<Double-1>',open_selected); tree.pack(fill='both',expand=True); ttk.Button(win,text='Mở thư mục đã chọn',command=open_selected).pack(pady=5)
    def close(self):
        if self.worker and self.worker.is_alive(): messagebox.showinfo('Đang xử lý','Bấm Dừng để kết thúc tiến trình xử lý trước khi đóng.'); return
        self.after_cancel(self.poll_timer)
        self.destroy()

if __name__=='__main__': App().mainloop()
