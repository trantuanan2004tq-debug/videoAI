import sqlite3
from tkinter import TclError
import tempfile
import unittest
import time
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

from app import App, UiEvents, connect_history, record, run_batch
from pipeline import Cancelled


class JobHistory(unittest.TestCase):
    def test_record_is_committed_and_connection_is_closed(self):
        with tempfile.TemporaryDirectory() as workspace, patch('app.DATA', Path(workspace)):
            record('video.mp4', 'Hoàn tất', 'ket-qua')
            with connect_history() as db:
                rows = db.execute('SELECT source, status, output FROM jobs').fetchall()
            self.assertEqual(rows, [('video.mp4', 'Hoàn tất', 'ket-qua')])
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute('SELECT 1')

    def test_busy_history_does_not_freeze_main_window(self):
        with tempfile.TemporaryDirectory() as workspace, patch('app.DATA', Path(workspace)):
            record('test.mp4', 'Hoàn tất', 'output')
            with connect_history() as writer, patch('app.messagebox.showerror') as show_error:
                writer.execute('BEGIN EXCLUSIVE')
                start = time.monotonic()
                App.history(Mock())
                delay = time.monotonic() - start
                self.assertLess(delay, 1.5, f'History blocked the UI for {delay:.2f}s')
                show_error.assert_called_once()
            with connect_history() as reader:
                self.assertEqual(reader.execute('SELECT COUNT(*) FROM jobs').fetchone(), (1,))

    def test_history_read_error_shows_an_actionable_message(self):
        window = Mock()
        with patch('app.connect_history', side_effect=sqlite3.OperationalError('database is locked')), \
             patch('app.messagebox.showerror') as show_error:
            App.history(window)
        show_error.assert_called_once()
        self.assertIn('database is locked', show_error.call_args.args[1])

    def test_failed_history_write_does_not_stop_batch_or_change_counts(self):
        events = []
        with tempfile.TemporaryDirectory() as workspace:
            dest = Path(workspace)
            broken = Mock(dest=dest)
            broken.run.side_effect = RuntimeError('video is unreadable')
            completed = Mock(dest=dest)
            completed.run.return_value = dest
            with patch('app.VideoJob', side_effect=[broken, completed]) as pipeline, \
                 patch('app.record', side_effect=sqlite3.OperationalError('database is locked')) as history:
                run_batch(['bad.mp4', 'good.mp4'], {'output': dest}, Event(), events.append)

            self.assertEqual(pipeline.call_count, 2)
            self.assertEqual(history.call_count, 2)
            self.assertIn(('path', str(dest)), events)
            self.assertIn('video is unreadable', (dest / 'error.log').read_text(encoding='utf-8'))
        self.assertTrue(any(kind == 'log' and 'database is locked' in text for kind, text in events))
        self.assertEqual(events[-1], ('done', 'Kết thúc: 1 thành công, 1 lỗi / 2 video.'))

    def test_cancellation_stops_remaining_videos_without_counting_a_failure(self):
        events = []
        stop = Event()

        def cancel():
            stop.set()
            raise Cancelled('Đã yêu cầu dừng.')

        with tempfile.TemporaryDirectory() as workspace:
            pipe = Mock(dest=Path(workspace))
            pipe.run.side_effect = cancel
            with patch('app.VideoJob', return_value=pipe) as pipeline, patch('app.record') as history:
                run_batch(['first.mp4', 'second.mp4'], {'output': Path(workspace)}, stop, events.append)
            pipeline.assert_called_once()
            history.assert_called_once_with('first.mp4', 'Đã dừng', pipe.dest, 'Đã yêu cầu dừng.')
            self.assertFalse((pipe.dest / 'error.log').exists())
        self.assertEqual(events[-1], ('done', 'Đã dừng: 0 thành công, 0 lỗi / 2 video.'))

    def test_empty_quoted_source_is_rejected_before_launch(self):
        window = Mock(worker=None)
        window._video_options = lambda: App._video_options(window)
        window.sources.get.return_value = '  ""  \n'
        window.output.get.return_value = 'ket-qua'
        with patch('app.tool') as tool, patch('app.messagebox.showerror') as show_error:
            App.start(window)
        tool.assert_not_called()
        show_error.assert_called_once_with('Cấu hình', 'Nhập ít nhất một nguồn và thư mục kết quả.')


class UiResponsiveness(unittest.TestCase):
    def window(self):
        window = Mock(worker=None, stop=Event(), events=UiEvents())
        window.poll = lambda: App.poll(window)
        window._video_options = lambda: App._video_options(window)
        window._voice_options.return_value = dict(voice='vi_VN-vais1000-medium', speaker_id=0)
        window.progress.get.return_value = 0
        return window

    def test_progress_bursts_are_coalesced_without_losing_done_or_path(self):
        window = self.window()
        window.events.put(('path', 'result'))
        for i in range(20000):
            window.events.put(('progress', i / 200))
            window.events.put(('log', f'line {i}'))
        window.events.put(('done', 'finished'))
        self.assertLessEqual(len(window.events.lines), 128)
        window.poll()
        window.progress.set.assert_called_once_with(19999 / 200)
        window.startbtn.configure.assert_called_with(state='normal')
        window.status.set.assert_called_with('finished')
        self.assertEqual(window.last, Path('result'))
        window.append.assert_called_once()
        self.assertIn('line 19999', window.append.call_args.args[0])
        self.assertEqual(window.events.drain(), ({}, []))

    def test_widget_error_keeps_polling_and_unlocks_buttons(self):
        window = self.window()
        window.append.side_effect = TclError('widget error')
        window.events.put(('log', 'line'))
        window.events.put(('done', 'finished'))
        window.poll()
        window.after.assert_called_once()
        window.startbtn.configure.assert_called_with(state='normal')
        window.stopbtn.configure.assert_called_with(state='disabled')

    def test_failed_thread_start_allows_retry(self):
        window = self.window()
        window.sources.get.return_value = 'file.mp4'
        window.output.get.return_value = 'output'
        window.music.get.return_value = 40
        window.mask.get.return_value = 0
        with patch('app.tool'), patch('app.threading.Thread') as thread, patch('app.messagebox.showerror') as show:
            thread.return_value.start.side_effect = RuntimeError("can't start new thread")
            App.start(window)
        self.assertIsNone(window.worker)
        window.startbtn.configure.assert_called_with(state='normal')
        window.stopbtn.configure.assert_called_with(state='disabled')
        show.assert_called_once()

    def test_open_output_strips_quotes_and_expands_path(self):
        with tempfile.TemporaryDirectory() as workspace:
            target = Path(workspace) / 'KetQua'
            window = self.window()
            window.last = None
            window.output.get.return_value = f'  "{target}"  '
            with patch('app.open_path') as opener:
                App.open_output(window)
            self.assertTrue(target.is_dir())
            opener.assert_called_once_with(target)

    def test_preview_falls_back_to_clean_video_when_sub_missing(self):
        with tempfile.TemporaryDirectory() as workspace:
            dest = Path(workspace)
            clean = dest / 'video_vi_clean.mp4'
            clean.write_bytes(b'mp4')
            window = self.window()
            window.last = dest
            with patch('app.open_path') as opener:
                App.preview(window)
            opener.assert_called_once_with(clean)

    def test_start_rejects_missing_cookies_and_extracts_share_url(self):
        window = self.window()
        window.sources.get.return_value = '7.12 复制打开抖音 https://v.douyin.com/xyz/！\n'
        window.output.get.return_value = 'output'
        window.music.get.return_value = 35
        window.mask.get.return_value = 0
        window.cookies.get.return_value = '/nonexistent/cookies.txt'
        with patch('app.tool'), patch('app.messagebox.showerror') as show:
            App.start(window)
        show.assert_called_once()
        self.assertIn('cookies', show.call_args.args[1].lower())

        window.cookies.get.return_value = ''
        with patch('app.tool'), patch('app.threading.Thread') as thread:
            App.start(window)
        sources_arg = thread.call_args.kwargs['args'][0]
        self.assertEqual(sources_arg, ['https://v.douyin.com/xyz/'])

    def test_start_validates_ai_translator_api_key(self):
        window = self.window()
        window.sources.get.return_value = 'file.mp4'
        window.output.get.return_value = 'output'
        window.music.get.return_value = 35
        window.mask.get.return_value = 0
        window.cookies.get.return_value = ''
        window.translator.get.return_value = 'gemini'
        window.translator_style.get.return_value = 'movie'
        window.translator_model.get.return_value = 'gemini-3.8-flash'
        window.translator_base_url.get.return_value = ''
        window.translator_api_key.get.return_value = '   '
        with patch('app.tool'), patch('app.messagebox.showerror') as show:
            App.start(window)
        show.assert_called_once()
        self.assertIn('API Key', show.call_args.args[1])

        window.translator.get.return_value = 'ollama'
        window.translator_model.get.return_value = 'qwen2.5:7b'
        window.translator_base_url.get.return_value = 'http://localhost:11434'
        with patch('app.tool'), patch('app.threading.Thread') as thread:
            App.start(window)
        opts_arg = thread.call_args.kwargs['args'][1]
        self.assertEqual(opts_arg['translator'], 'ollama')
        self.assertEqual(opts_arg['translator_style'], 'movie')
        self.assertEqual(opts_arg['translator_model'], 'qwen2.5:7b')
        self.assertFalse(opts_arg['review_subtitles'])
        self.assertTrue(opts_arg['translator_vision'])
        self.assertTrue(opts_arg['translator_proofread'])

    def test_video_job_review_subtitles_pauses_between_translate_and_render(self):
        from pipeline import Cancelled, Config, PHASES
        from supervisor import VideoJob

        with tempfile.TemporaryDirectory() as tmp:
            # Default review_subtitles=False never invokes review_callback
            cfg_off = Config('src.mp4', Path(tmp), review_subtitles=False)
            job_off = VideoJob(cfg_off, Mock(), Mock(), Event(), Mock())
            cb_off = Mock(return_value=True)
            with patch.object(job_off, '_execute') as exec_off:
                job_off.run(review_callback=cb_off)
            cb_off.assert_not_called()
            exec_off.assert_called_once_with(PHASES, job_off._limit())

            # review_subtitles=True + approved -> ('recognize', 'translate'), callback, then ('render',)
            cfg_on = Config('src.mp4', Path(tmp), review_subtitles=True)
            job_on = VideoJob(cfg_on, Mock(), Mock(), Event(), Mock())
            order = []
            with patch.object(job_on, '_execute', side_effect=lambda phases, limit: order.append(('exec', phases))):
                job_on.run(review_callback=lambda dest: (order.append(('review', dest)), True)[1])
            self.assertEqual(order[0], ('exec', ('recognize', 'translate')))
            self.assertEqual(order[1][0], 'review')
            self.assertEqual(order[2], ('exec', ('render',)))

            # review_subtitles=True + cancelled -> raises Cancelled without running render
            job_cancel = VideoJob(cfg_on, Mock(), Mock(), Event(), Mock())
            ran = []
            with patch.object(job_cancel, '_execute', side_effect=lambda phases, limit: ran.append(phases)):
                with self.assertRaises(Cancelled):
                    job_cancel.run(review_callback=lambda dest: False)
            self.assertEqual(ran, [('recognize', 'translate')])


if __name__ == '__main__':
    unittest.main()
