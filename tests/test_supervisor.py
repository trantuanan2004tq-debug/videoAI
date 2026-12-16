"""Exercise real child processes without a network connection or model weights."""
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

import launcher
from app import run_batch
from pipeline import Cancelled, Config, PHASES, python_cli
from supervisor import VideoJob, _events, _tool_progress, _windows_job

CHILD = """
import json, os, sys, time, subprocess
from pathlib import Path
assert sys.stdin.buffer.read(1) == b"1"
data = json.loads(os.environ['DORA_VIDEO_CONFIG'])
dest = Path(data['dest'])
phase = data['phase']
journal = (dest / 'progress.jsonl').open('a', encoding='utf-8')
def emit(key, value):
    print(json.dumps([key, value]), file=journal, flush=True)
print(os.getpid(), phase, flush=True)
"""


class WorkerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix='DoRa tiếng Việt ')
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.stop = Event()
        self.messages = []
        self.ticks = []
        self.job = VideoJob(Config('测试.mp4', self.root), self.messages.append, Mock(),
                            self.stop, self.ticks.append)
        env = patch.dict(os.environ, DORA_IDLE_TIMEOUT='8', LOCALAPPDATA=str(self.root))
        env.start()
        self.addCleanup(env.stop)

    def child(self, script):
        return patch('supervisor._command', return_value=[python_cli(), '-u', '-c', CHILD + script])

    def test_worker_exits_without_done_even_with_zero_status(self):
        with self.child("emit('stage', 'Whisper')\n"), self.assertRaisesRegex(RuntimeError, 'Whisper.*mã 0'):
            self.job.run()
        self.assertTrue((self.job.dest / 'worker.log').is_file())

    def test_crash_in_second_process_does_not_kill_batch_or_lose_subtitles(self):
        events = []
        with self.child("""
if phase == 'recognize':
    (dest / 'subtitle_zh.srt').write_text('first stage')
if phase == 'translate' and data['source'] == 'broken':
    emit('stage', 'MarianMT')
    os._exit(73)
emit('done', phase)
"""), patch('app.record') as record:
            run_batch(['broken', 'ok'], {'output': self.root}, self.stop, events.append)
        self.assertEqual([call.args[1] for call in record.call_args_list], ['Lỗi', 'Hoàn tất'])
        failed, completed = [call.args[2] for call in record.call_args_list]
        error = (failed / 'error.log').read_text(encoding='utf-8')
        self.assertIn('MarianMT', error)
        self.assertIn('0x00000049', error)
        self.assertTrue((failed / 'subtitle_zh.srt').is_file())
        self.assertIn(('path', str(completed)), events)
        self.assertEqual([v for k, v in events if k == 'done'], ['Kết thúc: 1 thành công, 1 lỗi / 2 video.'])
        pids = [line.split()[0] for line in (completed / 'worker.log').read_text().splitlines()
                if line and line[0].isdigit()]
        self.assertEqual(len(pids), len(PHASES))
        self.assertGreater(len(set(pids)), 1)

    def test_stop_interrupts_blocked_native_call(self):
        def stop_on_stage(text):
            if text.startswith('Whisper'):
                self.stop.set()
        self.job.status = stop_on_stage
        with self.child("emit('stage', 'Whisper')\ntime.sleep(20)"), self.assertRaisesRegex(Cancelled, 'Whisper'):
            self.job.run()

    def test_stop_also_terminates_child_of_worker(self):
        def stop_on_stage(text):
            if text.startswith('Demucs'):
                self.stop.set()
        self.job.status = stop_on_stage
        with self.child("""
script = "import time,sys,pathlib;time.sleep(1.5);pathlib.Path(sys.argv[1]).touch()"
child = subprocess.Popen([sys.executable, '-c', script, str(dest / 'orphan')])
emit('stage', 'Demucs')
child.wait(timeout=6)
"""), self.assertRaisesRegex(Cancelled, 'Demucs'):
            self.job.run()
        time.sleep(1.9)
        self.assertFalse((self.job.dest / 'orphan').exists())

    def test_timeout_ignores_repeated_messages_and_clock_updates(self):
        os.environ['DORA_IDLE_TIMEOUT'] = '1.6'
        with self.child("""
emit('stage', 'Piper')
for i in range(80):
    emit('log', 'still waiting')
    print('retry', flush=True)
    time.sleep(0.1)
"""), self.assertRaisesRegex(TimeoutError, 'Piper'):
            self.job.run()
        self.assertGreaterEqual(len(self.ticks), 2)
        self.assertIn('still waiting', self.messages)

    def test_real_worker_reports_initialization_failure(self):
        self.job.cfg.source = str(self.root / 'missing.mp4')
        with self.assertRaisesRegex(RuntimeError, 'worker.log'):
            self.job.run()
        self.assertIn('Traceback', (self.job.dest / 'worker.log').read_text(encoding='utf-8'))
        self.assertIn('"error"', (self.job.dest / 'progress.jsonl').read_text(encoding='utf-8'))

    def test_partial_event_is_retried_once_completed(self):
        record = json.dumps(['stage', 'dịch'], ensure_ascii=False).encode()
        stream = io.BytesIO(record[:-3])
        self.assertEqual(list(_events(stream)), [])
        self.assertEqual(stream.tell(), 0)
        stream.seek(0, 2)
        stream.write(record[-3:] + b'\n')
        stream.seek(0)
        self.assertEqual(list(_events(stream)), [['stage', 'dịch']])

    def test_tool_counter_does_not_follow_clock_or_log_noise(self):
        log = self.root / 'process.log'
        log.write_bytes(b'10%|#| 2.5/25.0 [00:02]\r10%|#| 2.5/25.0 [00:05]\nretry')
        self.assertEqual(_tool_progress(log), 2.5)
        log.write_bytes(b'1.2M/10M [00:10]')
        self.assertEqual(_tool_progress(log), 1_200_000)

    def test_invalid_timeout_cannot_disable_supervision(self):
        for value in ('0', 'nan', 'inf', '-1'):
            with self.subTest(value=value), patch.dict(os.environ, DORA_IDLE_TIMEOUT=value), self.assertRaises(ValueError):
                self.job.run()
        self.assertIsNone(self.job.dest)


    def test_stop_does_not_need_to_drain_the_whole_journal(self):
        events = io.BytesIO(b'["log","waiting"]\n' * 12000)
        self.job.dest = self.root
        self.job.log = lambda text: self.stop.set()
        proc = Mock()
        proc.poll.return_value = None
        with self.assertRaises(Cancelled):
            self.job._watch(proc, events, 2, 'recognize')
        self.assertLess(events.tell(), 5000)

    def test_fast_exit_drains_multiple_chunks_and_keeps_done(self):
        self.job.dest = self.root
        events = io.BytesIO(b'["log","line"]\n' * 500 + b'["done","render"]\n')
        proc = Mock()
        proc.poll.return_value = 0
        self.job._watch(proc, events, 5, 'render')
        self.assertEqual(len(self.messages), 500)

    def test_partial_oversize_line_does_not_read_whole_file(self):
        stream = io.BytesIO(b'X' * 300000)
        with self.assertRaisesRegex(RuntimeError, 'progress.jsonl'):
            list(_events(stream))
        self.assertLess(stream.tell(), 100000)

    def test_repeated_stage_and_retry_counter_do_not_hide_stall(self):
        self.job.dest = self.root
        proc = Mock()
        clock = [0.0]
        def tick(seconds):
            clock[0] += seconds
        self.job.stop = Mock()
        self.job.stop.is_set.return_value = False
        self.job.stop.wait.side_effect = tick
        proc.poll.side_effect = lambda: None if clock[0] < 8 else 73
        with patch('supervisor.time.monotonic', side_effect=lambda: clock[0]), \
                patch('supervisor._events', return_value=[('stage', 'Demucs')]), \
                patch('supervisor._tool_progress', side_effect=lambda path: 1 + int(clock[0]) % 2), \
                self.assertRaises(TimeoutError):
            self.job._watch(proc, io.BytesIO(), 2, 'render')
        self.assertLess(clock[0], 5)

    def test_bytes_written_counts_nested_demucs_stems(self):
        from supervisor import _bytes_written

        nested = self.root / '_work' / 'stems' / 'htdemucs' / 'original'
        nested.mkdir(parents=True)
        (nested / 'no_vocals.wav').write_bytes(b'x' * 4096)
        (self.root / '_work' / 'process.log').write_bytes(b'y' * 9999)
        self.assertEqual(_bytes_written(self.root), 4096)

    def test_multi_file_download_with_smaller_second_file_resets_counter(self):
        self.job.dest = self.root
        log = self.root / 'worker.log'
        log.write_bytes(b'')
        proc = Mock()
        clock = [0.0]

        def tick(seconds):
            clock[0] += seconds
            if 0.9 <= clock[0] < 1.2:
                log.write_bytes(b'100%|#| 484M/484M [00:01]\n')
            elif 2.4 <= clock[0] < 2.7:
                with log.open('ab') as f:
                    f.write(b'12%|#| 1.2M/10M [00:02]\n')
            elif 3.9 <= clock[0] < 4.2:
                with log.open('ab') as f:
                    f.write(b'50%|#| 5.0M/10M [00:03]\n')

        self.job.stop = Mock()
        self.job.stop.is_set.return_value = False
        self.job.stop.wait.side_effect = tick
        proc.poll.side_effect = lambda: None if clock[0] < 5.0 else 0
        events = io.BytesIO(b'["stage","Whisper small"]\n')

        def read_events(stream):
            if clock[0] == 0.0:
                return [('stage', 'Whisper small')]
            if clock[0] >= 5.0:
                return [('done', 'recognize')]
            return []

        with patch('supervisor.time.monotonic', side_effect=lambda: clock[0]), \
                patch('supervisor._events', side_effect=read_events):
            self.job._watch(proc, events, 2.2, 'recognize')

    def test_stale_log_from_previous_stage_does_not_mask_stall(self):
        self.job.dest = self.root
        log = self.root / 'worker.log'
        log.write_bytes(b'100%|#| 500M/500M [00:05]\n')
        proc = Mock()
        clock = [0.0]

        def tick(seconds):
            clock[0] += seconds
            with log.open('ab') as f:
                f.write(b'still waiting\n')

        self.job.stop = Mock()
        self.job.stop.is_set.return_value = False
        self.job.stop.wait.side_effect = tick
        proc.poll.side_effect = lambda: None if clock[0] < 8 else 73
        with patch('supervisor.time.monotonic', side_effect=lambda: clock[0]), \
                patch('supervisor._events', return_value=[]), \
                self.assertRaises(TimeoutError):
            self.job._watch(proc, io.BytesIO(), 2, 'translate')
        self.assertLess(clock[0], 4)

    def test_model_cache_growth_prevents_timeout_during_whisper_download(self):
        self.job.dest = self.root
        hf_hub = self.root / 'hf' / 'hub' / 'models--Systran--faster-whisper-small' / 'blobs'
        hf_hub.mkdir(parents=True)
        blob = hf_hub / 'model.incomplete'
        blob.write_bytes(b'0' * 1024)
        proc = Mock()
        clock = [0.0]

        def tick(seconds):
            clock[0] += seconds
            with blob.open('ab') as f:
                f.write(b'x' * 4096)

        self.job.stop = Mock()
        self.job.stop.is_set.return_value = False
        self.job.stop.wait.side_effect = tick
        proc.poll.side_effect = lambda: None if clock[0] < 4.0 else 0

        def read_events(stream):
            if clock[0] == 0.0:
                return [('stage', 'Whisper small · Tải mô hình')]
            if clock[0] >= 4.0:
                return [('done', 'recognize')]
            return []

        with patch.dict(os.environ, HF_HOME=str(self.root / 'hf')), \
                patch('supervisor.time.monotonic', side_effect=lambda: clock[0]), \
                patch('supervisor._events', side_effect=read_events):
            self.job._watch(proc, io.BytesIO(), 1.5, 'recognize')

    @unittest.skipUnless(sys.platform == 'win32', 'Windows job objects')
    def test_losing_last_job_handle_stops_worker_when_gui_dies(self):
        code = "import time,sys; sys.stdin.read(1); time.sleep(0.8); print('still running')"
        with subprocess.Popen([python_cli(), '-c', code], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
            try:
                job = _windows_job(proc)
                self.assertIsNotNone(job)
                kernel, handle = job
                try:
                    with proc.stdin:
                        proc.stdin.write(b'1')
                finally:
                    kernel.CloseHandle(handle)
                # Windows can use exit code zero when terminating a job on close.
                proc.wait(timeout=4)
                self.assertEqual(proc.stdout.read(), b'')
            finally:
                if proc.poll() is None:
                    proc.kill()


class LauncherTests(unittest.TestCase):
    def test_fatal_gui_exit_shows_diagnostic_path(self):
        with tempfile.TemporaryDirectory() as root, patch.dict(os.environ, LOCALAPPDATA=root), \
                patch('launcher.Path.is_file', return_value=True), patch('launcher.Tk'), \
                patch('launcher.subprocess.run', return_value=Mock(returncode=-1073741819)), \
                patch('launcher.messagebox.showerror') as show:
            launcher.main()
            show.assert_called_once()
            self.assertIn('0xC0000005', show.call_args.args[1])
            path = Path(root) / 'DoRaStudio' / 'startup.log'
            self.assertIn(str(path), show.call_args.args[1])
            self.assertIn('0xC0000005', path.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
