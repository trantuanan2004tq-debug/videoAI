"""Run one video outside Tk so even a stuck native call can be stopped."""
from __future__ import annotations

import json
import math
import os
import re
import signal
import subprocess
import sys
import time
import tempfile
from pathlib import Path
from threading import Event

from pipeline import DATA, PHASES, Cancelled, Config, Pipeline, model_environment, new_destination, preview_voice, python_cli

IDLE_SECONDS = 15 * 60
EVENT_BATCH = 128
MAX_EVENT_BYTES = 64 * 1024
NO_WINDOW = getattr(subprocess, 'CREATE_NO_WINDOW', 0)


def _worker():
    data = json.loads(os.environ.pop('DORA_VIDEO_CONFIG'))
    api_key = os.environ.pop('DORA_TRANSLATOR_API_KEY', '')
    tts_api_key = os.environ.pop('DORA_TTS_API_KEY', '')
    dest = Path(data.pop('dest'))
    phase = data.pop('phase')
    if api_key:
        data['translator_api_key'] = api_key
    if tts_api_key:
        data['tts_api_key'] = tts_api_key
    config = Config(**data)
    config.output = Path(config.output)
    if config.cookies_file:
        config.cookies_file = Path(config.cookies_file)
    with (dest / 'progress.jsonl').open('a', encoding='utf-8', buffering=1) as journal:
        def send(kind, value):
            if isinstance(value, str) and len(value) > 8000:
                value = value[:8000] + '…'
            print(json.dumps([kind, value], ensure_ascii=False), file=journal, flush=True)

        try:
            def stage(text):
                send('stage', text)

            if phase == 'voice_preview':
                model_environment()
                preview_voice(
                    config.voice, config.speaker_id, dest, stage,
                    speed=config.voice_speed,
                    tts_provider=config.tts_provider,
                    tts_voice=config.tts_voice,
                    tts_pitch=config.tts_pitch,
                    tts_api_key=config.tts_api_key,
                    vieneu_mode=config.vieneu_mode,
                )
            else:
                pipe = Pipeline(config, lambda s: send('log', s), lambda p: send('progress', p),
                                Event(), stage=stage)
                pipe.run_phase(phase, dest)
        except Exception as exc:
            send('error', str(exc) or type(exc).__name__)
            raise
        send('done', phase)


def _command():
    return [python_cli(), '-X', 'faulthandler', '-u', str(Path(__file__).resolve()), '--worker']


def _windows_job(proc):
    """Group the worker and its children before it starts importing AI libraries."""
    if sys.platform != 'win32':
        return None
    import ctypes
    from ctypes.wintypes import DWORD, HANDLE
    from ctypes import c_size_t, c_longlong, c_ulonglong

    class BasicLimits(ctypes.Structure):
        _fields_ = [
            ('process_time', c_longlong), ('job_time', c_longlong), ('flags', DWORD),
            ('min_working_set', c_size_t), ('max_working_set', c_size_t), ('active_limit', DWORD),
            ('affinity', c_size_t), ('priority', DWORD), ('scheduling', DWORD),
        ]

    class ExtendedLimits(ctypes.Structure):
        _fields_ = [('basic', BasicLimits), ('io_counters', c_ulonglong * 6),
                    ('memory_limits_and_peaks', c_size_t * 4)]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateJobObjectW.restype = HANDLE
    kernel.AssignProcessToJobObject.argtypes = (HANDLE, HANDLE)
    kernel.SetInformationJobObject.argtypes = (HANDLE, ctypes.c_int, ctypes.c_void_p, DWORD)
    kernel.TerminateJobObject.argtypes = (HANDLE, ctypes.c_uint)
    kernel.CloseHandle.argtypes = (HANDLE,)
    handle = kernel.CreateJobObjectW(None, None)
    if handle:
        # Keep explicit tree termination as a fallback if Windows restricts job limits.
        limits = ExtendedLimits()
        limits.basic.flags = 0x2000  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        if not kernel.SetInformationJobObject(handle, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
            import logging
            logging.warning('DoRa: Windows job limits unavailable (%s)', ctypes.get_last_error())
        # CPython's Popen holds the original process handle, so no PID lookup is needed.
        if kernel.AssignProcessToJobObject(handle, int(proc._handle)):
            return kernel, handle
        kernel.CloseHandle(handle)
    return None


def _stop_tree(proc, job):
    if job:
        kernel, handle = job
        try:
            # Also reap descendants when the worker itself died unexpectedly.
            if kernel.TerminateJobObject(handle, 1):
                proc.wait(timeout=5)
                return
        finally:
            kernel.CloseHandle(handle)
    if proc.poll() is not None:
        return
    try:
        if sys.platform == 'win32':
            # Stop this job's descendants (including FFmpeg started by yt-dlp).
            taskkill = Path(os.environ['SystemRoot']) / 'System32' / 'taskkill.exe'
            subprocess.run([str(taskkill), '/PID', str(proc.pid), '/T', '/F'],
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, timeout=5, creationflags=NO_WINDOW)
        else:
            os.killpg(proc.pid, signal.SIGKILL)
    except (OSError, subprocess.TimeoutExpired):
        pass
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=5)


def _events(stream):
    # A record may be only partially written while the worker is still running.
    while True:
        offset = stream.tell()
        line = stream.readline(MAX_EVENT_BYTES + 1)
        if len(line) > MAX_EVENT_BYTES:
            raise RuntimeError('Bản ghi progress.jsonl quá dài. Kiểm tra worker.log.')
        if not line.endswith(b'\n'):
            stream.seek(offset)
            return
        try:
            event = json.loads(line)
            if not isinstance(event, list) or len(event) != 2:
                raise ValueError('Expected an event pair')
        except (ValueError, TypeError) as exc:
            raise RuntimeError('Bản ghi progress.jsonl không hợp lệ. Kiểm tra worker.log.') from exc
        yield event


def _bytes_written(dest):
    # Count media, never retries, log spam or the UI clock.
    work = dest / '_work'
    size = 0
    candidates = list(dest.glob('*.wav'))
    if work.is_dir():
        candidates.extend(work.rglob('*'))
    for path in candidates:
        try:
            if path.suffix != '.log' and path.is_file():
                size += path.stat().st_size
        except FileNotFoundError:
            pass  # yt-dlp and the renderer rename completed files.
    return size


_TQDM_RE = re.compile(
    rb'(?<![\d.])(\d{1,20}(?:\.\d{1,9})?)([kKMGT]?)/(\d{1,20}(?:\.\d{1,9})?)([kKMGT]?)\s*\['
)


def _scale_unit(value: bytes, unit: bytes) -> float:
    return float(value) * 1000 ** (b'KMGT'.index(unit.upper()) + 1 if unit else 0)


def _read_tqdm(path: Path, min_offset: int = 0) -> tuple[float, float] | None:
    try:
        with path.open('rb') as f:
            file_size = path.stat().st_size
            if file_size <= min_offset:
                return None
            start = max(min_offset, file_size - 8192)
            f.seek(start)
            counters = _TQDM_RE.findall(f.read(file_size - start))
    except OSError:
        return None
    if not counters:
        return None
    value, unit, total, total_unit = counters[-1]
    return _scale_unit(value, unit), _scale_unit(total, total_unit)


def _file_size(path: Path) -> int:
    try:
        return path.stat().st_size
    except OSError:
        return 0


def _tool_progress(path):
    """Return the latest tqdm transfer/separation counter, ignoring elapsed time."""
    parsed = _read_tqdm(path)
    return parsed[0] if parsed is not None else None


def _is_model_download_stage(stage: str) -> bool:
    return any(token in stage for token in ('Tải mô hình', 'Tải ', 'Kiểm tra và tải', 'Demucs'))


def _model_cache_bytes() -> int:
    roots = [
        Path(os.environ.get('HF_HOME', str(DATA / 'models' / 'huggingface'))) / 'hub',
        Path(os.environ.get('TORCH_HOME', str(DATA / 'models' / 'torch'))) / 'hub' / 'checkpoints',
    ]
    total = 0
    for root in roots:
        if not root.is_dir():
            continue
        try:
            for path in root.rglob('*'):
                try:
                    if path.suffix != '.lock' and path.is_file():
                        total += path.stat().st_size
                except OSError:
                    pass
        except OSError:
            pass
    return total


class VideoJob:
    def __init__(self, config, log, progress, stop, status):
        self.cfg, self.log, self.progress = config, log, progress
        self.stop, self.status = stop, status
        self.dest = None

    def run(self, *, review_callback=None):
        limit = self._limit()
        self.dest = new_destination(self.cfg.output)
        self.log(f'Thư mục kết quả: {self.dest}')
        if review_callback is not None and getattr(self.cfg, 'review_subtitles', False):
            self._execute(('recognize', 'translate'), limit)
            self.status('Đang chờ bạn xem & sửa phụ đề…')
            self.log('Tạm dừng trước khi lồng tiếng để bạn xem & chỉnh sửa phụ đề tiếng Việt…')
            approved = bool(review_callback(self.dest))
            if self.stop.is_set() or not approved:
                raise Cancelled(f'Đã dừng sau khi xem phụ đề. Bản dịch được giữ tại: {self.dest}')
            self.log('Đã xác nhận phụ đề. Tiếp tục lồng tiếng & xuất video…')
            self._execute(('render',), limit)
        else:
            self._execute(PHASES, limit)
        return self.dest

    def preview_voice(self):
        limit = self._limit()
        with tempfile.TemporaryDirectory(prefix='DoRa-preview-') as folder:
            self.dest = Path(folder)
            self._execute(('voice_preview',), limit)

    def _limit(self):
        if self.stop.is_set():
            raise Cancelled('Đã yêu cầu dừng.')
        limit = float(os.environ.get('DORA_IDLE_TIMEOUT', IDLE_SECONDS))
        if not math.isfinite(limit) or limit <= 0:
            raise ValueError('DORA_IDLE_TIMEOUT phải là số giây dương hữu hạn.')
        return limit

    def _execute(self, phases, limit):
        env = dict(os.environ, PYTHONIOENCODING='utf-8', PYTHONUTF8='1', PYTHONUNBUFFERED='1')
        for secret_var in ('OPENAI_API_KEY', 'GEMINI_API_KEY', 'GOOGLE_API_KEY', 'DORA_TRANSLATOR_API_KEY', 'DORA_TTS_API_KEY'):
            env.pop(secret_var, None)
        api_key = getattr(self.cfg, 'translator_api_key', '') or ''
        tts_api_key = getattr(self.cfg, 'tts_api_key', '') or ''
        safe_cfg = {k: v for k, v in vars(self.cfg).items() if k not in ('translator_api_key', 'tts_api_key')}
        with (self.dest / 'worker.log').open('ab') as log, (self.dest / 'progress.jsonl').open('w+b') as events:
            for phase in phases:
                if self.stop.is_set():
                    raise Cancelled('Đã yêu cầu dừng.')
                phase_env = dict(env)
                phase_env['DORA_VIDEO_CONFIG'] = json.dumps(
                    dict(safe_cfg, dest=self.dest, phase=phase), default=str,
                )
                if phase == 'translate' and api_key:
                    phase_env['DORA_TRANSLATOR_API_KEY'] = api_key
                if phase in ('render', 'voice_preview') and tts_api_key:
                    phase_env['DORA_TTS_API_KEY'] = tts_api_key
                log.write(f'\n--- {phase} ---\n'.encode('ascii'))
                log.flush()
                proc = subprocess.Popen(_command(), env=phase_env, stdin=subprocess.PIPE,
                                        stdout=log, stderr=subprocess.STDOUT, creationflags=NO_WINDOW,
                                        start_new_session=sys.platform != 'win32')
                job = None
                try:
                    job = _windows_job(proc)
                    # Release the worker only after assigning its Windows job.
                    with proc.stdin:
                        proc.stdin.write(b'1')
                    self._watch(proc, events, limit, phase)
                finally:
                    _stop_tree(proc, job)

    def _stage_log(self, stage: str) -> Path:
        return self.dest / ('_work/process.log' if stage.startswith(('Demucs', 'yt-dlp')) else 'worker.log')

    def _watch(self, proc, events, limit, phase):
        stage = f'Khởi động {phase}'
        last = started = time.monotonic()
        next_tick = 0
        percent = written = 0
        cache_written = _model_cache_bytes() if _is_model_download_stage(stage) else 0
        counter = None
        counter_total = None
        log_start = _file_size(self._stage_log(stage))
        last_log_size = log_start
        done = False
        failure = None
        while True:
            # Check exit first, then drain all final events, even on a fast exit.
            code = proc.poll()
            count = 0
            for kind, value in _events(events):
                if self.stop.is_set():
                    raise Cancelled(f'Đã dừng tại bước {stage}.')
                count += 1
                if kind == 'stage' and value != stage:
                    stage = value
                    self.log(stage)
                    last = started = time.monotonic()
                    next_tick = written = 0
                    cache_written = _model_cache_bytes() if _is_model_download_stage(stage) else 0
                    counter = None
                    counter_total = None
                    log_start = _file_size(self._stage_log(stage))
                    last_log_size = log_start
                elif kind == 'log':
                    self.log(value)
                elif kind == 'progress':
                    if percent < value <= 100:
                        percent = value
                        last = time.monotonic()
                        self.progress(value)
                elif kind == 'error':
                    failure = value
                elif kind == 'done':
                    done = value == phase
                if count == EVENT_BATCH:
                    break

            if code is not None and count == EVENT_BATCH:
                continue  # Drain a fast worker's final records before checking its exit code.
            if code is not None:
                if code == 0 and done and not failure:
                    return
                detail = failure or f'Tiến trình thoát bất thường (mã {code}, 0x{code & 0xffffffff:08X}).'
                if phase == 'voice_preview':
                    raise RuntimeError(f'{stage} — {detail}')
                raise RuntimeError(f'{stage} — {detail} Xem {self.dest / "worker.log"}')
            if self.stop.is_set():
                raise Cancelled(f'Đã dừng tại bước {stage}.')

            now = time.monotonic()
            if now >= next_tick or now - last >= limit:
                size = _bytes_written(self.dest)
                path = self._stage_log(stage)
                log_size = _file_size(path)
                parsed = _read_tqdm(path, log_start) if log_size > log_start else None
                current = _tool_progress(path) if (log_start == 0 or parsed is not None) else None
                total = parsed[1] if parsed is not None else None
                if size > written:
                    written, last = size, now
                if _is_model_download_stage(stage):
                    cache_size = _model_cache_bytes()
                    if cache_size > cache_written:
                        cache_written, last = cache_size, now
                if current is not None:
                    # Reset counter when a new tqdm bar with a different total begins in fresh log output.
                    if total is not None and counter_total is not None and total != counter_total and log_size > last_log_size:
                        counter, counter_total, last = current, total, now
                    elif counter is None or current > counter:
                        counter, last = current, now
                        if total is not None:
                            counter_total = total
                last_log_size = max(last_log_size, log_size)
                elapsed = int(now - started)
                self.status(f'{stage} · {elapsed // 60:02d}:{elapsed % 60:02d}')
                next_tick = now + 1
                if now - last >= limit:
                    if phase == 'voice_preview':
                        raise TimeoutError(f'{stage} — đã dừng nghe thử sau {limit:g} giây không có tiến triển.')
                    raise TimeoutError(
                        f'{stage} — không có tiến triển trong {limit:g} giây. '
                        f'Đã dừng video này. Xem {self.dest / "worker.log"} và thư mục _work.'
                    )
            if count < EVENT_BATCH:
                self.stop.wait(0.2)


if __name__ == '__main__' and sys.argv[1:] == ['--worker']:
    if sys.stdin.buffer.read(1) == b'1':
        _worker()
