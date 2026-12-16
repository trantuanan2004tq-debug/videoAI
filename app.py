from __future__ import annotations
import os, sqlite3, subprocess, sys, threading, traceback
from contextlib import closing, contextmanager
from collections import deque
from pathlib import Path
from tkinter import Tk, TclError, StringVar, BooleanVar, DoubleVar, IntVar, Text, Frame, Label, END, messagebox, filedialog, ttk
from pipeline import Config, Cancelled, DATA, extract_source, tool
from supervisor import VideoJob
from updater import apply_code_patch, check_for_update, download_installer, launch_installer, relaunch_app
from version import APP_VERSION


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
        self.title(f'DoRa Studio {APP_VERSION} | AI Video Translator'); self.geometry('960x760'); self.minsize(820,650)
        self.configure(bg='#f3f6fa'); self.events=UiEvents(); self.stop=threading.Event(); self.worker=None; self.update_check_worker=None; self.last=None
        self.output=StringVar(value=str(Path.home()/'DoRaStudio')); self.whisper=StringVar(value='small'); self.keep=BooleanVar(value=True)
        self.burn=BooleanVar(value=True); self.export_clean=BooleanVar(value=False); self.cookies=StringVar(value='')
        self.music=DoubleVar(value=35); self.mask=IntVar(value=0); self.progress=DoubleVar(value=0); self.status=StringVar(value='Sẵn sàng')
        style=ttk.Style(self); style.theme_use('clam'); style.configure('TFrame',background='#f3f6fa'); style.configure('TLabel',background='#f3f6fa',foreground='#18324a',font=('Segoe UI',10)); style.configure('TCheckbutton',background='#f3f6fa',font=('Segoe UI',10)); style.configure('TButton',padding=7,font=('Segoe UI',10)); style.configure('Accent.TButton',background='#1467b4',foreground='white',font=('Segoe UI',11,'bold')); style.map('Accent.TButton',background=[('active','#0c508e'),('disabled','#a6b8ca')]); style.configure('Horizontal.TProgressbar',background='#1467b4')
        main=ttk.Frame(self,padding=16); main.pack(fill='both',expand=True); main.columnconfigure(0,weight=1); main.rowconfigure(6,weight=1)
        header=Frame(main,bg='#14283e',padx=16,pady=11); header.grid(row=0,column=0,sticky='ew',pady=(0,10))
        Label(header,text=f'DoRa Studio  /  {APP_VERSION}',bg='#14283e',fg='white',font=('Segoe UI',21,'bold')).pack(anchor='w'); Label(header,text='TRUNG → VIỆT   •   GIỌNG NỮ OFFLINE   •   FULL HD   •   KHÔNG CẦN CAPCUT',bg='#14283e',fg='#adcbe6',font=('Segoe UI',10)).pack(anchor='w')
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
        actions=ttk.Frame(main); actions.grid(row=4,column=0,sticky='ew',pady=(0,8)); self.startbtn=ttk.Button(actions,text='▶  Bắt đầu xử lý',style='Accent.TButton',command=self.start); self.startbtn.pack(side='left'); self.stopbtn=ttk.Button(actions,text='Dừng',state='disabled',command=self.cancel); self.stopbtn.pack(side='left',padx=6)
        self.updatebtn=ttk.Button(actions,text='Cập nhật',command=lambda:self.check_updates(manual=True)); self.updatebtn.pack(side='right')
        ttk.Button(actions,text='Lịch sử',command=self.history).pack(side='right',padx=(0,5)); ttk.Button(actions,text='Xem video',command=self.preview).pack(side='right',padx=5); ttk.Button(actions,text='Mở kết quả',command=self.open_output).pack(side='right')
        progress=ttk.Frame(main); progress.grid(row=5,column=0,sticky='ew'); ttk.Progressbar(progress,variable=self.progress,maximum=100).pack(fill='x'); ttk.Label(progress,textvariable=self.status).pack(anchor='w',pady=4)
        logs=ttk.Frame(main); logs.grid(row=6,column=0,sticky='nsew'); self.log=Text(logs,height=8,wrap='word',font=('Consolas',10),bg='white',fg='#23354a',state='disabled',relief='flat',padx=8,pady=6); bar=ttk.Scrollbar(logs,command=self.log.yview); self.log.configure(yscrollcommand=bar.set); bar.pack(side='right',fill='y'); self.log.pack(side='left',fill='both',expand=True)
        ttk.Label(main,text='Lần đầu cần Internet tải mô hình. Chỉ xử lý video có quyền sử dụng; không vượt DRM/đăng nhập.').grid(row=7,column=0,sticky='w',pady=(8,0))
        self.protocol('WM_DELETE_WINDOW',self.close); self.after(100,self.poll); self.after(2000,lambda:self.check_updates(manual=False))
        self.append(f'DoRa Studio v{APP_VERSION} sẵn sàng. Không yêu cầu API key. Mô hình sẽ được lưu trong LocalAppData/DoRaStudio/models.')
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

    def start(self):
        if self.worker and self.worker.is_alive(): return
        lines = self.sources.get('1.0', END).splitlines()
        cleaned_sources = (extract_source(line) for line in lines)
        sources = list(dict.fromkeys(source for source in cleaned_sources if source))
        output = self.output.get().strip().strip('"').strip()
        try:
            if not sources or not output:
                raise ValueError('Nhập ít nhất một nguồn và thư mục kết quả.')
            music, mask = float(self.music.get()), int(self.mask.get())
            if not 0<=music<=100 or not 0<=mask<=40: raise ValueError('Nhạc nền 0–100%, vùng che 0–40%.')
            raw_cookies = self.cookies.get()
            cookies_text = raw_cookies.strip().strip('"').strip() if isinstance(raw_cookies, str) else ''
            cookies_path = Path(cookies_text).expanduser() if cookies_text else None
            if cookies_path and not cookies_path.is_file():
                raise ValueError(f'File cookies không tồn tại: {cookies_path}')
            tool('ffmpeg'); tool('ffprobe')
            burn = bool(self.burn.get())
            export_clean = bool(self.export_clean.get())
            opts = dict(
                output=Path(output).expanduser(),
                whisper=self.whisper.get(),
                keep_music=self.keep.get(),
                burn=burn,
                export_clean=export_clean,
                music_volume=music / 100,
                mask_percent=mask,
                cookies_file=cookies_path,
            )
        except Exception as exc: messagebox.showerror('Cấu hình',str(exc)); return
        self.stop.clear(); self.startbtn.configure(state='disabled'); self.stopbtn.configure(state='normal'); self.progress.set(0); self.last=None
        if hasattr(self, 'updatebtn'):
            self.updatebtn.configure(state='disabled')
        try:
            self.worker = threading.Thread(target=run_batch, args=(sources, opts, self.stop, self.events.put), daemon=True)
            self.worker.start()
        except (RuntimeError, OSError, MemoryError) as exc:
            self.worker = None
            self.startbtn.configure(state='normal')
            self.stopbtn.configure(state='disabled')
            if hasattr(self, 'updatebtn'):
                self.updatebtn.configure(state='normal')
            self.status.set('Không thể bắt đầu xử lý.')
            messagebox.showerror('DoRa Studio', f'Không khởi tạo được luồng xử lý. Chi tiết: {exc}')
            return
        self.status.set('Đang xử lý…')
    def cancel(self): self.stop.set(); self.stopbtn.configure(state='disabled'); self.status.set('Đang dừng video và các tiến trình con…')
    def poll(self):
        try:
            values, lines = self.events.drain()
            if 'path' in values:
                self.last = Path(values['path'])
            if 'done' in values:
                self.startbtn.configure(state='normal')
                self.stopbtn.configure(state='disabled')
                if hasattr(self, 'updatebtn'):
                    self.updatebtn.configure(state='normal')
                self.status.set(values['done'])
                lines.append(values['done'])
            if 'progress' in values:
                self.progress.set(values['progress'])
            if 'done' not in values and 'status' in values and not self.stop.is_set():
                self.status.set(f"{self.progress.get():.0f}% · {values['status']}")
            if lines:
                self.append('\n'.join(lines)[-65536:])
            if 'update_checked' in values:
                self._on_update_checked(*values['update_checked'])
            if 'update_applied' in values:
                self._on_update_applied(*values['update_applied'])
        except (TclError, UnicodeError):
            self.report_callback_exception(*sys.exc_info())
        finally:
            if self.winfo_exists():
                self.after(100, self.poll)

    def check_updates(self, manual=True):
        if self.worker and self.worker.is_alive():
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
        if hasattr(self, 'updatebtn') and not (self.worker and self.worker.is_alive()):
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
            self.updatebtn.configure(text=f'Cập nhật (v{info.new_version})')
        if not manual:
            self.append(f'Có bản cập nhật mới v{info.new_version}. Bấm nút "Cập nhật" để nâng cấp.')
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
        if self.worker and self.worker.is_alive():
            return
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

        self.worker = threading.Thread(target=job, daemon=True)
        self.worker.start()

    def _on_update_applied(self, mode, payload, error):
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
        self.destroy()

if __name__=='__main__': App().mainloop()
