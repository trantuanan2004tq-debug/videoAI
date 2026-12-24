import hashlib
import json
from dataclasses import replace
import shutil
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from threading import Event
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

from pipeline import (
    RATE, Cancelled, Config, Pipeline, Segment, _marian_model_dir, _media_duration, _render_size,
    _subtitle_style, atempo_filters, extract_source, normalize_segments, timestamp, write_srt,
)

class Helpers(unittest.TestCase):
    def test_timestamp(self):
        self.assertEqual(timestamp(3661.234), '01:01:01,234')
        self.assertEqual(timestamp(59.9999), '00:01:00,000')
    def test_normalize(self):
        rows = normalize_segments([Segment(1,2,'二'),Segment(-1,1.2,'一'),Segment(2,4,'三')],2.5)
        self.assertEqual([(s.start,s.end) for s in rows],[(0,1.2),(1.2,2),(2,2.5)])
    def test_atempo(self):
        self.assertEqual(atempo_filters(4), 'atempo=2.0,atempo=2.00000000')
    def test_atempo_rejects_nonpositive_and_nonfinite_values(self):
        for value in (0, -1, float('inf'), float('-inf'), float('nan')):
            with self.subTest(value=value), self.assertRaises(ValueError):
                atempo_filters(value)

    def test_extract_source_handles_share_text_and_local_files(self):
        self.assertEqual(
            extract_source('7.12 复制打开抖音 https://v.douyin.com/abc123/！'),
            'https://v.douyin.com/abc123/',
        )
        self.assertEqual(
            extract_source('  "https://www.youtube.com/watch?v=dQw4w9WgXcQ"  '),
            'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
        )
        with tempfile.TemporaryDirectory() as d:
            local = Path(d) / 'video.mp4'
            local.write_bytes(b'ok')
            self.assertEqual(extract_source(f'  "{local}"  '), str(local))

    def test_subtitle_style_varies_by_orientation_and_mask(self):
        portrait = _subtitle_style(1080, 1920, 0)
        landscape = _subtitle_style(1920, 1080, 0)
        masked = _subtitle_style(1080, 1920, 20)
        self.assertIn('FontSize=12', portrait)
        self.assertIn('MarginV=36', portrait)
        self.assertIn('FontSize=16', landscape)
        self.assertIn('MarginV=18', landscape)
        self.assertIn('MarginV=14', masked)

    def test_duration_uses_valid_stream_then_container(self):
        self.assertEqual(_media_duration({'duration': '1.5'}, {'format': {'duration': '2.5'}}), 1.5)
        for invalid in (None, '', 'N/A', '0.000000', -1, 'Infinity', 'NaN'):
            with self.subTest(duration=invalid):
                self.assertEqual(_media_duration({'duration': invalid}, {'format': {'duration': '2.5'}}), 2.5)

    def test_duration_rejects_metadata_without_valid_length(self):
        with self.assertRaisesRegex(RuntimeError, 'thời lượng'):
            _media_duration({'duration': None}, {'format': None})

    def test_render_size_tolerates_bad_rotation_and_respects_valid_rotation(self):
        stream = {'width': 160, 'height': 90, 'side_data_list': [{'rotation': 'N/A'}], 'tags': {'rotate': 'nan'}}
        self.assertEqual(_render_size(stream), (1920, 1080))
        stream['tags']['rotate'] = '-89.999'
        self.assertEqual(_render_size(stream), (1080, 1920))
        stream['side_data_list'][0]['rotation'] = 0
        self.assertEqual(_render_size(stream), (1920, 1080))
        self.assertEqual(_render_size({'width': 100, 'height': 100}), (1080, 1080))

    def test_render_size_rejects_missing_dimensions(self):
        with self.assertRaisesRegex(RuntimeError, 'chiều rộng'):
            _render_size({'height': 90})

    def test_srt(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.srt'; write_srt(p,[Segment(0,1,'你好','Xin chào')],'vi')
            self.assertIn('00:00:00,000 --> 00:00:01,000\nXin chào',p.read_text(encoding='utf-8-sig'))

class ExportSafety(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory(prefix='DoRa fixture ')
        self.addCleanup(workspace.cleanup)
        self.dest = Path(workspace.name)
        self.work = self.dest / '_work'
        self.work.mkdir()
        self.events = []
        self.stop = Event()
        with patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'):
            self.pipe = Pipeline(Config('unused', self.dest), self.events.append, lambda value: None, self.stop)
        self.pipe.dest, self.pipe.work = self.dest, self.work

    def test_cancel(self):
        self.stop.set()
        with self.assertRaises(Cancelled):
            self.pipe.check()

    def test_failed_mp4_keeps_partial_file_in_work_dir(self):
        def render_then_fail(*args, cwd=None):
            args[-1].write_bytes(b'partial MP4')
            raise RuntimeError('disk full')

        with patch.object(self.pipe, 'ff', side_effect=render_then_fail), self.assertRaisesRegex(RuntimeError, 'disk full'):
            self.pipe._render_mp4('video_vi_clean.mp4')
        self.assertFalse((self.dest / 'video_vi_clean.mp4').exists())
        self.assertTrue((self.work / 'video_vi_clean.mp4').exists())

    def test_mp4_is_exposed_only_after_successful_render(self):
        def render(*args, cwd=None):
            self.assertEqual(cwd, self.dest)
            self.assertFalse((self.dest / 'video_vi_sub.mp4').exists())
            args[-1].write_bytes(b'completed MP4 fixture')

        with patch.object(self.pipe, 'ff', side_effect=render):
            self.pipe._render_mp4('video_vi_sub.mp4', cwd=self.dest)
        self.assertEqual((self.dest / 'video_vi_sub.mp4').read_bytes(), b'completed MP4 fixture')
        self.assertFalse((self.work / 'video_vi_sub.mp4').exists())

    def test_render_requires_nonempty_mp4(self):
        def empty_render(*args, cwd=None):
            args[-1].touch()

        with patch.object(self.pipe, 'ff', side_effect=empty_render), self.assertRaisesRegex(RuntimeError, 'FFmpeg'):
            self.pipe._render_mp4('video_vi_sub.mp4')
        self.assertFalse((self.dest / 'video_vi_sub.mp4').exists())

    def test_cleanup_failure_keeps_result_and_process_log(self):
        final = self.dest / 'video_vi_sub.mp4'
        final.write_bytes(b'completed result')
        (self.work / 'process.log').write_text('FFmpeg completed', encoding='utf-8')
        with patch('pipeline.shutil', wraps=shutil) as filesystem:
            filesystem.rmtree.side_effect = PermissionError('file in use')
            self.pipe._cleanup_work()
        self.assertEqual(final.read_bytes(), b'completed result')
        self.assertEqual((self.dest / 'process.log').read_text(encoding='utf-8'), 'FFmpeg completed')
        self.assertTrue(self.work.is_dir())
        self.assertTrue(any('Không dọn được' in message for message in self.events))


class PhaseHandoff(unittest.TestCase):
    def test_impossible_wav_or_disk_size_rejected_before_ffmpeg(self):
        for duration, free, message in [('1e100', 10**15, 'WAV'), ('30', 4_000_000, 'dung lượng')]:
            with self.subTest(duration=duration), tempfile.TemporaryDirectory() as tmp, \
                    patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'), \
                    patch('pipeline.shutil.disk_usage', return_value=SimpleNamespace(free=free)):
                pipe = Pipeline(Config('source.mp4', Path(tmp)), Mock(), Mock(), Event())
                pipe.acquire = Mock(return_value=Path('source.mp4'))
                pipe.probe = Mock(return_value={'streams': [
                    {'codec_type': 'video', 'width': 90, 'height': 160, 'index': 0, 'duration': duration},
                    {'codec_type': 'audio'},
                ]})
                pipe.ff = Mock(side_effect=AssertionError('should not start FFmpeg'))
                with self.assertRaisesRegex(RuntimeError, message):
                    pipe.run_phase('recognize', Path(tmp))
                pipe.ff.assert_not_called()

    def test_new_instances_read_previous_phase_files(self):
        with tempfile.TemporaryDirectory(prefix='DoRa Việt ') as tmp, \
                patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'):
            dest = Path(tmp)
            video = dest / 'Nguồn.mp4'
            video.write_bytes(b'fixture')
            config = Config(str(video), dest, keep_music=False)

            def instance():
                return Pipeline(config, Mock(), Mock(), Event())

            first = instance()
            first.probe = Mock(return_value={'streams': [
                {'codec_type': 'video', 'width': 90, 'height': 160, 'index': 2, 'duration': '1.5'},
                {'codec_type': 'audio'},
            ]})
            first.ff = Mock()
            first.transcribe = Mock(return_value=[Segment(0.2, 1.0, '你好')])
            first.run_phase('recognize', dest)
            self.assertIn('你好', (dest / 'subtitle_zh.srt').read_text(encoding='utf-8-sig'))

            second = instance()
            def translate(rows):
                self.assertEqual(rows[0].zh, '你好')
                rows[0].vi = 'Xin chào'
            second.translate = translate
            second.run_phase('translate', dest)
            self.assertIn('Xin chào', (dest / 'subtitle_vi.srt').read_text(encoding='utf-8-sig'))

            third = instance()
            third.dub = Mock()
            def render(*args, cwd=None):
                Path(args[-1]).write_bytes(b'output fixture')
            third.ff = Mock(side_effect=render)
            third.run_phase('render', dest)
            rows, duration, _ = third.dub.call_args.args
            self.assertEqual(rows, [Segment(0.2, 1.0, '你好', 'Xin chào')])
            self.assertEqual(duration, 1.5)
            self.assertIn('0:2', third.ff.call_args_list[1].args)
            self.assertTrue((dest / 'video_vi_clean.mp4').exists())
            self.assertTrue((dest / 'video_vi_sub.mp4').exists())
            self.assertFalse((dest / '_work').exists())


class MarianCache(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.folder = Path(workspace.name)
        for name in ('config.json', 'source.spm', 'target.spm', 'vocab.json', 'pytorch_model.bin'):
            (self.folder / name).write_bytes(b'test data')
        self.model = 'Helsinki-NLP/opus-mt-zh-vi'
        self.hub = ModuleType('huggingface_hub')
        self.hub.constants = SimpleNamespace(HF_HUB_OFFLINE=False)
        self.hub.snapshot_download = Mock(return_value=str(self.folder))
        self.errors = ModuleType('huggingface_hub.errors')
        self.errors.LocalEntryNotFoundError = type('LocalEntryNotFoundError', (Exception,), {})
        modules = patch.dict(sys.modules, {'huggingface_hub': self.hub, 'huggingface_hub.errors': self.errors})
        modules.start()
        self.addCleanup(modules.stop)

    def test_partial_cache_is_repaired_online(self):
        source = self.folder / 'source.spm'
        source.unlink()

        def snapshot(model, **kwargs):
            if not kwargs.get('local_files_only'):
                source.write_bytes(b'recovered tokenizer file')
            return str(self.folder)

        self.hub.snapshot_download.side_effect = snapshot
        self.assertEqual(_marian_model_dir(self.model, Mock()), self.folder)
        calls = self.hub.snapshot_download.call_args_list
        self.assertEqual(len(calls), 2)
        self.assertTrue(calls[0].kwargs['local_files_only'])
        self.assertIn('*.spm', calls[1].kwargs['allow_patterns'])

    def test_incomplete_offline_cache_reports_missing_file(self):
        (self.folder / 'source.spm').unlink()
        self.hub.constants.HF_HUB_OFFLINE = True
        with self.assertRaisesRegex(RuntimeError, 'offline.*source[.]spm'):
            _marian_model_dir(self.model, Mock())
        self.hub.snapshot_download.assert_called_once_with(self.model, local_files_only=True)

    def test_complete_offline_cache_needs_no_download(self):
        self.hub.constants.HF_HUB_OFFLINE = True
        self.assertEqual(_marian_model_dir(self.model, Mock()), self.folder)
        self.hub.snapshot_download.assert_called_once_with(self.model, local_files_only=True)

    def test_empty_cached_weight_triggers_redownload(self):
        weights = self.folder / 'pytorch_model.bin'
        weights.write_bytes(b'')

        def snapshot(model, **kwargs):
            if kwargs.get('force_download'):
                weights.write_bytes(b'recovered weights')
            return str(self.folder)

        self.hub.snapshot_download.side_effect = snapshot
        self.assertEqual(_marian_model_dir(self.model, Mock()), self.folder)
        self.assertTrue(self.hub.snapshot_download.call_args.kwargs['force_download'])


class PipelineFixes(unittest.TestCase):
    def _make_pipe(self, dest: Path, **kwargs):
        with patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'):
            pipe = Pipeline(Config(kwargs.pop('source', 'unused'), dest, **kwargs), Mock(), Mock(), Event())
        pipe.dest = dest
        pipe.work = dest / '_work'
        pipe.work.mkdir(exist_ok=True)
        return pipe

    def test_acquire_extracts_share_url_and_passes_cookies(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            cookies = dest / 'cookies.txt'
            cookies.write_text('# Netscape HTTP Cookie File\n', encoding='utf-8')
            pipe = self._make_pipe(
                dest,
                source='7.12 复制打开抖音 https://v.douyin.com/abc123/！',
                cookies_file=cookies,
            )

            def fake_run(args, cwd=None):
                (pipe.work / 'source.mp4').write_bytes(b'video')

            pipe.run_command = Mock(side_effect=fake_run)
            with patch('pipeline.optional_tool', side_effect=lambda name: '/bin/deno' if name == 'deno' else None):
                result = pipe.acquire()
            self.assertEqual(result, pipe.work / 'source.mp4')
            cmd = pipe.run_command.call_args.args[0]
            self.assertIn('--js-runtimes', cmd)
            self.assertIn('deno:/bin/deno', cmd)
            self.assertIn('--cookies', cmd)
            self.assertIn(str(cookies.resolve()), cmd)
            self.assertEqual(cmd[-1], 'https://v.douyin.com/abc123/')

    def test_new_destination_reports_defender_hint(self):
        from pipeline import new_destination

        with patch('pathlib.Path.mkdir', side_effect=FileNotFoundError('[WinError 2] blocked')):
            with self.assertRaisesRegex(RuntimeError, 'Windows Defender'):
                new_destination(Path('C:/Users/demo/Videos/DoRaStudio'))

    def test_acquire_rejects_missing_cookies_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            pipe = self._make_pipe(
                dest,
                source='https://example.com/video',
                cookies_file=dest / 'missing.txt',
            )
            pipe.run_command = Mock()
            with self.assertRaisesRegex(RuntimeError, 'cookies'):
                pipe.acquire()
            pipe.run_command.assert_not_called()

    def test_dub_skips_empty_tts_wav_and_uses_gap_without_atempo(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            logs = []
            pipe = self._make_pipe(dest)
            pipe.log = logs.append
            pipe.voice_model = Mock(return_value=None)
            pipe.probe = Mock(side_effect=AssertionError('WAV duration should not call ffprobe'))

            def fake_synth(voice, text, path):
                with wave.open(str(path), 'wb') as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(RATE)
                    if text == '...':
                        w.writeframes(b'')
                    else:
                        # 0.90s voice for a 0.50s original segment followed by a 0.60s gap.
                        w.writeframes(b'\x01\x00' * round(0.90 * RATE))

            ff_calls = []

            def fake_ff(*args, cwd=None):
                ff_calls.append(args)
                out_wav = Path(args[-1])
                with wave.open(str(out_wav), 'wb') as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(RATE)
                    w.writeframes(b'\x02\x00' * round(0.90 * RATE))

            pipe.synthesize = fake_synth
            pipe.ff = fake_ff
            rows = [
                Segment(0.0, 0.4, '…', '...'),
                Segment(0.5, 1.0, '你好', 'Xin chào tất cả mọi người'),
                Segment(1.6, 2.0, '再见', 'Tạm biệt'),
            ]
            out_wav = dest / 'voice_vi.wav'
            pipe.dub(rows, 2.5, out_wav)
            self.assertTrue(any('giữ im lặng' in msg for msg in logs))
            # Segment 2 borrows the gap up to 1.56s, so 0.90s fits with factor == 1.0 -> zero ffmpeg spawns!
            self.assertEqual(ff_calls, [])
            with wave.open(str(out_wav), 'rb') as w:
                self.assertEqual(w.getnframes(), round(2.5 * RATE))

    def test_render_sub_only_skips_clean_and_encodes_from_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            source = dest / 'in.mp4'
            source.write_bytes(b'src')
            pipe = self._make_pipe(dest, source=str(source), keep_music=False, burn=True, export_clean=False)
            pipe.dub = Mock()

            def fake_ff(*args, cwd=None):
                Path(args[-1]).write_bytes(b'out')

            pipe.ff = Mock(side_effect=fake_ff)
            pipe._render([Segment(0.2, 0.8, '你好', 'Xin chào')], str(source), 1.0, 1080, 1920, 0)
            self.assertFalse((dest / 'video_vi_clean.mp4').exists())
            self.assertTrue((dest / 'video_vi_sub.mp4').exists())
            # Only 2 ff calls total: audio_mix.wav + video_vi_sub.mp4 (no clean MP4 pass).
            self.assertEqual(pipe.ff.call_count, 2)
            sub_args = pipe.ff.call_args_list[1].args
            self.assertIn(str(source.resolve()), sub_args)
            self.assertNotIn('video_vi_clean.mp4', sub_args)
            self.assertIn('FontSize=12', sub_args[sub_args.index('-vf') + 1])

    def test_piper_offline_and_zero_byte_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            model_file = dest / 'voice.onnx'
            cfg_file = dest / 'voice.onnx.json'
            model_file.write_bytes(b'')
            cfg_file.write_bytes(b'{}')
            hub = ModuleType('huggingface_hub')
            hub.constants = SimpleNamespace(HF_HUB_OFFLINE=True)
            errors = ModuleType('huggingface_hub.errors')
            errors.LocalEntryNotFoundError = type('LocalEntryNotFoundError', (Exception,), {})
            piper_mod = ModuleType('piper')
            loaded = SimpleNamespace(config=SimpleNamespace(num_speakers=1, sample_rate=22050))
            piper_mod.PiperVoice = SimpleNamespace(load=Mock(return_value=loaded))
            import pipeline as pl
            fixture = replace(pl.VOICES[0],
                              model_md5=hashlib.md5(b'onnx-weights', usedforsecurity=False).hexdigest(),
                              config_md5=hashlib.md5(b'{}', usedforsecurity=False).hexdigest())

            def fake_download(repo, filename, **kwargs):
                target = cfg_file if filename.endswith('.json') else model_file
                if kwargs.get('force_download'):
                    target.write_bytes(b'onnx-weights')
                return str(target)

            hub.hf_hub_download = Mock(side_effect=fake_download)
            pipe = self._make_pipe(dest)
            with patch.dict(sys.modules, {
                'huggingface_hub': hub,
                'huggingface_hub.errors': errors,
                'piper_tts': piper_mod,
            }), patch.object(pl, 'VOICES', (fixture,)):
                with self.assertRaisesRegex(RuntimeError, 'offline'):
                    pipe.voice_model()
                hub.constants.HF_HUB_OFFLINE = False
                self.assertIs(pipe.voice_model(), loaded)
                self.assertTrue(any(c.kwargs.get('force_download') for c in hub.hf_hub_download.call_args_list))

    def test_whisper_cache_repairs_missing_or_truncated_model_bin(self):
        from pipeline import _whisper_model_dir

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            (folder / 'config.json').write_text('{}', encoding='utf-8')
            (folder / 'tokenizer.json').write_text('{}', encoding='utf-8')
            (folder / 'vocabulary.txt').write_text('a\n', encoding='utf-8')
            (folder / 'model.bin').write_bytes(b'short')  # truncated / LFS stub

            hub = ModuleType('huggingface_hub')
            hub.constants = SimpleNamespace(HF_HUB_OFFLINE=True)
            errors = ModuleType('huggingface_hub.errors')
            errors.LocalEntryNotFoundError = type('LocalEntryNotFoundError', (Exception,), {})

            def fake_snapshot(repo_id, **kwargs):
                if kwargs.get('force_download'):
                    (folder / 'model.bin').write_bytes(b'x' * 2048)
                return str(folder)

            hub.snapshot_download = Mock(side_effect=fake_snapshot)
            with patch('pipeline.WHISPER_MIN_MODEL_BYTES', 1024), patch.dict(sys.modules, {
                'huggingface_hub': hub,
                'huggingface_hub.errors': errors,
            }):
                with self.assertRaisesRegex(RuntimeError, 'offline.*model\\.bin'):
                    _whisper_model_dir('small', Mock())
                hub.constants.HF_HUB_OFFLINE = False
                self.assertEqual(_whisper_model_dir('small', Mock(), Mock()), folder)
                self.assertTrue(any(c.kwargs.get('force_download') for c in hub.snapshot_download.call_args_list))

    def test_transcribe_retries_clean_download_when_ct2_cannot_open_model_bin(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            model_dir = dest / 'model'
            model_dir.mkdir()
            pipe = self._make_pipe(dest)

            fake_seg = SimpleNamespace(start=0.1, end=0.9, text='你好')
            fake_model = Mock()
            fake_model.transcribe.return_value = ([fake_seg], None)
            fw = ModuleType('faster_whisper')
            fw.WhisperModel = Mock(side_effect=[RuntimeError("Unable to open file 'model.bin'"), fake_model])

            with patch.dict(sys.modules, {'faster_whisper': fw}), \
                    patch('pipeline._whisper_model_dir', return_value=model_dir) as resolver:
                rows = pipe.transcribe(dest / 'a.wav', 2.0)
            self.assertEqual(len(rows), 1)
            self.assertEqual(resolver.call_count, 2)
            self.assertTrue(resolver.call_args_list[1].kwargs.get('force'))

    def test_write_srt_skips_empty_lines_and_dub_skips_blank_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            srt = dest / 'sub.srt'
            rows = [
                Segment(0.0, 0.5, '一', 'Một'),
                Segment(0.6, 1.0, '…', ''),
                Segment(1.1, 1.6, '二', 'Hai'),
            ]
            write_srt(srt, rows, 'vi')
            content = srt.read_text(encoding='utf-8-sig')
            self.assertIn('1\n00:00:00,000 --> 00:00:00,500\nMột', content)
            self.assertIn('2\n00:00:01,100 --> 00:00:01,600\nHai', content)
            self.assertNotIn('3\n', content)

            pipe = self._make_pipe(dest)
            pipe.voice_model = Mock(return_value=None)
            synth = Mock()
            pipe.synthesize = synth
            pipe.dub([Segment(0.2, 0.8, '…', '   ')], 1.0, dest / 'voice.wav')
            synth.assert_not_called()


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'),'Need FFmpeg on PATH')
class RenderSmoke(unittest.TestCase):
    def test_landscape_mask_and_music(self):
        self.render_case('160x90', (1920,1080), True, 10)
    def test_portrait_no_music(self):
        self.render_case('90x160', (1080,1920), False, 0)
    def render_case(self, size, expected, keep_music, mask_percent):
        ffmpeg=shutil.which('ffmpeg')
        with tempfile.TemporaryDirectory(prefix='DoRa tiếng Việt ') as d:
            base=Path(d); source=base/'video tiếng Trung.mp4'
            subprocess.run([ffmpeg,'-v','error','-y','-f','lavfi','-i',f'color=c=blue:s={size}:r=10:d=2','-f','lavfi','-i','sine=frequency=330:duration=2','-c:v','libx264','-pix_fmt','yuv420p','-c:a','aac','-shortest',str(source)],check=True)
            class MockPipeline(Pipeline):
                def transcribe(self,audio,duration): return [Segment(0.2,0.9,'你好'),Segment(1.2,1.7,'谢谢')]
                def translate(self,rows):
                    rows[0].vi='Xin chào'; rows[1].vi='Cảm ơn'
                def separate(self,audio): return audio  # synthetic tone as a background stem
                def voice_model(self): return None
                def synthesize(self,voice,text,path):
                    subprocess.run([ffmpeg,'-v','error','-y','-f','lavfi','-i','sine=frequency=600:duration=0.95','-c:a','pcm_s16le',str(path)],check=True)
            pipeline=MockPipeline(Config(str(source),base/'Kết quả',keep_music=keep_music,mask_percent=mask_percent),lambda s:None,lambda p:None,Event())
            dest=pipeline.run()
            for filename in ('video_vi_clean.mp4','video_vi_sub.mp4','subtitle_vi.srt','voice_vi.wav','audio_mix.wav','transcript.json'):
                self.assertGreater((dest/filename).stat().st_size,0)
            for filename in ('video_vi_clean.mp4','video_vi_sub.mp4'):
                info=pipeline.probe(dest/filename); video=next(s for s in info['streams'] if s['codec_type']=='video')
                self.assertEqual((video['width'],video['height']),expected)
                self.assertTrue(any(s['codec_type']=='audio' for s in info['streams']))
            self.assertEqual((dest/'background.wav').exists(),keep_music)
            with wave.open(str(dest/'voice_vi.wav'),'rb') as f:
                self.assertEqual(f.getnframes(),2*RATE)
                self.assertEqual(f.readframes(int(.2*RATE)),b'\0'*(int(.2*RATE)*2))
            self.assertFalse((dest/'_work').exists())
            self.assertEqual(json.loads((dest/'transcript.json').read_text(encoding='utf-8'))[0]['vi'],'Xin chào')


class AiTranslatorTests(unittest.TestCase):
    def test_settings_roundtrip_and_corrupt_fallback(self):
        import pipeline as pl
        with tempfile.TemporaryDirectory() as tmp, patch.object(pl, 'DATA', Path(tmp)):
            defaults = pl.load_settings()
            self.assertEqual(defaults['translator'], 'gemini')
            self.assertEqual(defaults['translator_style'], 'movie')
            defaults['translator'] = 'openai'
            defaults['translator_style'] = 'tiktok'
            defaults['providers']['gemini']['api_key'] = 'secret-gem-123'
            defaults['providers']['openai']['api_key'] = 'secret-groq-456'
            pl.save_settings(defaults)
            loaded = pl.load_settings()
            self.assertEqual(loaded['translator'], 'openai')
            self.assertEqual(loaded['translator_style'], 'tiktok')
            self.assertEqual(loaded['providers']['gemini']['api_key'], 'secret-gem-123')
            self.assertEqual(loaded['providers']['openai']['api_key'], 'secret-groq-456')
            (Path(tmp) / 'settings.json').write_text('{broken json', encoding='utf-8')
            recovered = pl.load_settings()
            self.assertEqual(recovered['translator'], 'gemini')

    def test_build_prompt_includes_style_duration_context_and_glossary(self):
        import pipeline as pl
        batch = [(3, Segment(4.0, 6.5, '哪吒快跑！'))]
        sys_p, usr_p = pl._build_translation_prompt(
            batch, 'movie', [('师父救命', 'Sư phụ cứu con')], {'哪吒': 'Na Tra'},
        )
        self.assertIn('phim/hoạt hình', sys_p)
        self.assertIn('max_words', usr_p)
        self.assertIn('"sec": 2.5', usr_p)
        self.assertIn('"哪吒": "Na Tra"', usr_p)
        self.assertIn('Sư phụ cứu con', usr_p)

    def test_parse_translation_json_handles_think_tags_fences_and_glossary(self):
        import pipeline as pl
        raw = (
            '<think>Analyzing pronouns and timing...</think>\n'
            '```json\n'
            '{"items": [{"id": 1, "vi": "  Na Tra, chạy mau!  "}, {"id": 2, "vi": "Sư phụ đợi con!"}], '
            '"glossary": {"哪吒": "Na Tra"}}\n'
            '```'
        )
        mapped, glossary = pl._parse_translation_json(raw)
        self.assertEqual(mapped, {1: 'Na Tra, chạy mau!', 2: 'Sư phụ đợi con!'})
        self.assertEqual(glossary, {'哪吒': 'Na Tra'})

    def test_llm_translate_carries_glossary_and_context_across_batches(self):
        import pipeline as pl
        seen_prompts = []

        def fake_gemini(sys_p, usr_p, model, api_key, stop, log=None, **kw):
            seen_prompts.append(usr_p)
            self.assertEqual(api_key, 'test-key')
            if len(seen_prompts) == 1:
                return json.dumps({
                    'items': [{'id': 1, 'vi': 'Na Tra tới rồi!'}, {'id': 2, 'vi': 'Sư phụ cẩn thận!'}],
                    'glossary': {'哪吒': 'Na Tra', '师父': 'Sư phụ'},
                }, ensure_ascii=False), 'gemini-3.8-flash'
            return json.dumps({
                'items': [{'id': 3, 'vi': 'Na Tra không sợ đâu!'}],
                'glossary': {},
            }, ensure_ascii=False), 'gemini-3.8-flash'

        with tempfile.TemporaryDirectory() as tmp, \
                patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'), \
                patch.object(pl, 'LLM_BATCH_SIZE', 2), \
                patch.object(pl, '_call_gemini', side_effect=fake_gemini):
            cfg = Config(
                'src.mp4', Path(tmp),
                translator='gemini', translator_model='gemini-3.8-flash',
                translator_style='movie', translator_api_key='test-key',
            )
            pipe = Pipeline(cfg, Mock(), Mock(), Event())
            rows = [
                Segment(0.0, 2.0, '哪吒来了！'),
                Segment(2.0, 4.0, '师父小心！'),
                Segment(4.0, 6.0, '哪吒不怕！'),
            ]
            pipe.translate(rows)
            self.assertEqual([r.vi for r in rows], ['Na Tra tới rồi!', 'Sư phụ cẩn thận!', 'Na Tra không sợ đâu!'])
            self.assertEqual(len(seen_prompts), 2)
            self.assertIn('"哪吒": "Na Tra"', seen_prompts[1])
            self.assertIn('Sư phụ cẩn thận!', seen_prompts[1])

    def test_gemini_404_falls_back_to_next_free_model(self):
        import pipeline as pl
        calls = []

        def fake_post(url, payload, headers, stop, **kw):
            calls.append((url, headers))
            self.assertEqual(headers.get('x-goog-api-key'), 'gem-key')
            self.assertNotIn('gem-key', url)
            if 'gemini-3.8-flash' in url:
                raise pl._HttpStatusError(404, 'Not found')
            return {
                'candidates': [{'content': {'parts': [{'text': '{"items":[{"id":1,"vi":"Xin chào"}]}'}]}}]
            }

        with patch.object(pl, '_http_post_json', side_effect=fake_post):
            text, used = pl._call_gemini('sys', 'usr', 'gemini-3.8-flash', 'gem-key', Event())
        self.assertEqual(used, 'gemini-3.5-flash-lite')
        self.assertIn('Xin chào', text)
        self.assertEqual(len(calls), 2)

        cfg_38 = pl._gemini_generation_config('gemini-3.8-flash')
        self.assertNotIn('temperature', cfg_38)
        self.assertEqual(cfg_38['thinkingConfig'], {'thinkingLevel': 'low'})
        cfg_lite = pl._gemini_generation_config('gemini-3.5-flash-lite')
        self.assertEqual(cfg_lite['thinkingConfig'], {'thinkingLevel': 'minimal'})

        with self.assertRaisesRegex(RuntimeError, 'Groq'):
            pl._call_gemini('sys', 'usr', 'gemini-3.8-flash', 'gsk_wrong_tab', Event())
        with self.assertRaisesRegex(RuntimeError, 'Gemini'):
            pl._call_openai_compat('sys', 'usr', 'qwen/qwen3.8-27b', '', 'AIzaWrongTab', Event())

        def fake_timeout_then_ok(url, payload, headers, stop, **kw):
            if 'gemini-3.8-flash' in url:
                raise RuntimeError('Không kết nối được máy chủ dịch AI: The read operation timed out')
            return {'candidates': [{'content': {'parts': [{'text': '{"items":[{"id":1,"vi":"Ổn rồi"}]}'}]}}]}

        with patch.object(pl, '_http_post_json', side_effect=fake_timeout_then_ok):
            text2, used2 = pl._call_gemini('sys', 'usr', 'gemini-3.8-flash', 'AIzaValidKey', Event())
        self.assertEqual(used2, 'gemini-3.5-flash-lite')
        self.assertIn('Ổn rồi', text2)

    def test_gemini_daily_quota_429_rotates_and_remembers_exhausted(self):
        import io
        from urllib.error import HTTPError
        import pipeline as pl

        secs = pl._parse_retry_after_seconds('Please retry in 19h42m52.178754938s.')
        self.assertIsNotNone(secs)
        self.assertGreater(secs, 70000)
        self.assertTrue(pl._is_daily_quota_error('Quota exceeded. Please retry in 19h42m52s.', secs))
        self.assertFalse(pl._is_daily_quota_error('Please retry in 8.5s.', 8.5))

        hit_urls = []

        class FakeResp:
            def __init__(self, body: str):
                self._body = body.encode('utf-8')

            def read(self):
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=60):
            hit_urls.append(req.full_url)
            if 'gemini-3.8-flash' in req.full_url:
                err_body = json.dumps({
                    'error': {
                        'code': 429,
                        'message': 'You exceeded your current quota. Please retry in 19h42m52.178754938s.',
                    }
                }).encode('utf-8')
                raise HTTPError(req.full_url, 429, 'Too Many Requests', {}, io.BytesIO(err_body))
            return FakeResp(json.dumps({
                'candidates': [{'content': {'parts': [{'text': '{"items":[{"id":1,"vi":"Dịch mượt rồi!"}]}'}]}}]
            }))

        exhausted = set()
        with patch('pipeline.urlopen', side_effect=fake_urlopen):
            txt1, used1 = pl._call_gemini('sys', 'usr', 'gemini-3.8-flash', 'AIzaKey', Event(), exhausted=exhausted)
            txt2, used2 = pl._call_gemini('sys', 'usr', 'gemini-3.8-flash', 'AIzaKey', Event(), exhausted=exhausted)
        self.assertEqual(used1, 'gemini-3.5-flash-lite')
        self.assertEqual(used2, 'gemini-3.5-flash-lite')
        self.assertIn('gemini-3.8-flash', exhausted)
        # gemini-3.8-flash was only hit ONCE (no wasted retries on daily quota, skipped on 2nd call)
        self.assertEqual(sum('gemini-3.8-flash' in u for u in hit_urls), 1)
        self.assertIn('Dịch mượt rồi!', txt1)
        self.assertIn('Dịch mượt rồi!', txt2)

    def test_http_exception_retries_and_gemini_400_and_groq_fallback(self):
        from http.client import RemoteDisconnected
        import pipeline as pl

        # RemoteDisconnected is caught and retried cleanly
        attempts = {'n': 0}

        class FakeResp:
            def read(self):
                return b'{"ok": true}'

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def flake_then_ok(req, timeout=60):
            attempts['n'] += 1
            if attempts['n'] == 1:
                raise RemoteDisconnected('Remote end closed connection without response')
            return FakeResp()

        with patch('pipeline.urlopen', side_effect=flake_then_ok):
            res = pl._http_post_json('https://example.test/api', {'a': 1}, {}, Event(), max_retries=2)
        self.assertEqual(res, {'ok': True})
        self.assertEqual(attempts['n'], 2)

        # Gemini 400 invalid API key stops immediately without cycling 7 models
        seen_invalid = []
        def fake_invalid(url, payload, headers, stop, **kw):
            seen_invalid.append(url)
            raise pl._HttpStatusError(400, 'API key not valid', detail='API key not valid. Please pass a valid API key.')

        with patch.object(pl, '_http_post_json', side_effect=fake_invalid):
            with self.assertRaisesRegex(RuntimeError, 'API Key không hợp lệ'):
                pl._call_gemini('sys', 'usr', 'gemini-3.5-flash-lite', 'AIzaBad', Event())
        self.assertEqual(len(seen_invalid), 1)

        # Groq 429 on primary model falls back to next production model
        groq_models = []
        def fake_groq(url, payload, headers, stop, **kw):
            groq_models.append(payload['model'])
            if payload['model'] == 'qwen/qwen3.8-27b':
                raise pl._HttpStatusError(429, 'TPD reached', daily_quota=True, detail='tokens per day')
            return {'choices': [{'message': {'content': '{"items":[{"id":1,"vi":"Nhanh quá!"}]}'}}]}

        with patch.object(pl, '_http_post_json', side_effect=fake_groq):
            txt, used = pl._call_openai_compat('sys', 'usr', 'qwen/qwen3.8-27b', 'https://api.groq.com/openai/v1', 'gsk_ok', Event())
        self.assertEqual(used, 'openai/gpt-oss-120b')
        self.assertEqual(groq_models, ['qwen/qwen3.8-27b', 'openai/gpt-oss-120b'])
        self.assertIn('Nhanh quá!', txt)

    def test_lenient_parser_and_safety_bisection_and_chinese_echo_retry(self):
        import pipeline as pl

        # Trailing commas + alternative keys
        mapped, _ = pl._parse_translation_json(
            '{"translations": [{"index": "1", "vietnamese": "Xin chào",},]}',
            expected_ids=[1],
        )
        self.assertEqual(mapped, {1: 'Xin chào'})

        # Single-item plain-text fallback
        mapped_plain, _ = pl._parse_translation_json('Xin chào mọi người!', expected_ids=[7])
        self.assertEqual(mapped_plain, {7: 'Xin chào mọi người!'})

        # Safety block on a 2-segment chunk bisects into 1-segment calls and skips only the blocked line
        def fake_gemini_blocked(sys_p, usr_p, model, api_key, stop, log=None, **kw):
            if '杀掉他' in usr_p and '你好' in usr_p:
                raise pl._ContentBlockedError('SAFETY')
            if '杀掉他' in usr_p:
                raise pl._ContentBlockedError('SAFETY')
            return '{"items":[{"id":2,"vi":"Xin chào"}]}', 'gemini-3.5-flash-lite'

        with tempfile.TemporaryDirectory() as tmp, \
                patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'), \
                patch.object(pl, '_call_gemini', side_effect=fake_gemini_blocked):
            pipe = Pipeline(
                Config('src.mp4', Path(tmp), translator='gemini', translator_api_key='AIzaOk'),
                Mock(), Mock(), Event(),
            )
            rows = [Segment(0.0, 2.0, '杀掉他'), Segment(2.0, 4.0, '你好')]
            pipe.translate(rows)
            self.assertEqual(rows[0].vi, '')
            self.assertEqual(rows[1].vi, 'Xin chào')

        # Untranslated Chinese echo on attempt 1 is retried automatically
        retry_calls = {'n': 0}
        def fake_echo_then_vi(sys_p, usr_p, model, api_key, stop, log=None, **kw):
            retry_calls['n'] += 1
            if retry_calls['n'] == 1:
                return '{"items":[{"id":1,"vi":"今天天气真好啊"}]}', 'gemini-3.5-flash-lite'
            return '{"items":[{"id":1,"vi":"Hôm nay trời đẹp quá"}]}', 'gemini-3.5-flash-lite'

        with tempfile.TemporaryDirectory() as tmp, \
                patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'), \
                patch.object(pl, '_call_gemini', side_effect=fake_echo_then_vi):
            pipe = Pipeline(
                Config('src.mp4', Path(tmp), translator='gemini', translator_api_key='AIzaOk'),
                Mock(), Mock(), Event(),
            )
            rows = [Segment(0.0, 2.0, '今天天气真好啊')]
            pipe.translate(rows)
            self.assertEqual(rows[0].vi, 'Hôm nay trời đẹp quá')
            self.assertEqual(retry_calls['n'], 2)

    def test_openai_compat_and_ollama_clients_and_secret_stripping(self):
        import pipeline as pl
        with patch.object(pl, '_http_post_json', return_value={
            'choices': [{'message': {'content': '<think>ok</think>{"items":[{"id":1,"vi":"Chào bạn"}]}'}}]
        }) as post_mock:
            out = pl.test_translator_connection(
                'openai', model='qwen/qwen3.8-27b', base_url='https://api.groq.com/openai/v1', api_key='gsk_test',
            )
            self.assertIn('Chào bạn', out)
            self.assertTrue(post_mock.call_args.args[0].endswith('/chat/completions'))
            self.assertEqual(post_mock.call_args.args[2]['Authorization'], 'Bearer gsk_test')

        with patch.object(pl, '_http_post_json', return_value={
            'message': {'content': '{"items":[{"id":1,"vi":"Chào buổi sáng"}]}'}
        }) as post_mock:
            out = pl.test_translator_connection('ollama', model='qwen2.5:7b', base_url='http://localhost:11434')
            self.assertIn('Chào buổi sáng', out)
            self.assertTrue(post_mock.call_args.args[0].endswith('/api/chat'))

        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict('os.environ', {'DORA_TRANSLATOR_API_KEY': 'secret', 'GEMINI_API_KEY': 'secret2'}), \
                patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'):
            pipe = Pipeline(Config('src.mp4', Path(tmp), translator_api_key='secret'), Mock(), Mock(), Event())
            self.assertNotIn('DORA_TRANSLATOR_API_KEY', pipe.env)
            self.assertNotIn('GEMINI_API_KEY', pipe.env)
            self.assertNotIn('OPENAI_API_KEY', pipe.env)


class SpeedOptimizationTests(unittest.TestCase):
    def test_render_size_keep_resolution_avoids_upscaling_and_caps_4k(self):
        self.assertEqual(_render_size({'width': 1280, 'height': 720}, keep_resolution=True), (1280, 720))
        self.assertEqual(_render_size({'width': 720, 'height': 1280}, keep_resolution=True), (720, 1280))
        self.assertEqual(_render_size({'width': 3840, 'height': 2160}, keep_resolution=True), (1920, 1080))
        self.assertEqual(_render_size({'width': 853, 'height': 480}, keep_resolution=True), (852, 480))
        self.assertEqual(_render_size({'width': 1280, 'height': 720}, keep_resolution=False), (1920, 1080))

    def test_in_memory_pcm_resampler_avoids_ffmpeg_for_16khz_and_uses_atempo_when_needed(self):
        import pipeline as pl
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            work = dest / '_work'
            work.mkdir()
            with patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'):
                pipe = Pipeline(Config('src.mp4', dest), Mock(), Mock(), Event())
            pipe.dest, pipe.work = dest, work
            pipe.voice_model = Mock(return_value=None)

            def fake_synth(voice, text, path):
                with wave.open(str(path), 'wb') as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(16000)
                    # 0.5s for seg 1 (fits 1.0s slot -> no ffmpeg), 2.0s for seg 2 (needs atempo -> ffmpeg)
                    dur = 0.5 if text == 'Ngắn' else 2.0
                    w.writeframes(b'\x10\x00' * round(dur * 16000))

            ff_calls = []

            def fake_ff(*args, cwd=None):
                ff_calls.append(args)
                with wave.open(str(Path(args[-1])), 'wb') as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(RATE)
                    w.writeframes(b'\x20\x00' * round(1.0 * RATE))

            pipe.synthesize = fake_synth
            pipe.ff = fake_ff
            out = dest / 'voice_vi.wav'
            pipe.dub([Segment(0.0, 1.0, '短', 'Ngắn'), Segment(1.2, 2.0, '长', 'Dài quá mức')], 2.2, out)
            # Only segment 2 (factor > 1.0) should spawn ffmpeg!
            self.assertEqual(len(ff_calls), 1)
            self.assertIn('atempo=', ff_calls[0][ff_calls[0].index('-af') + 1])
            with wave.open(str(out), 'rb') as w:
                self.assertEqual(w.getnframes(), round(2.2 * RATE))
            self.assertEqual(len(pl._read_pcm_at_rate(work / 'tts_source.wav', RATE, 100)), 200)

    def test_separate_supports_fast_ffmpeg_mode_and_multithreaded_demucs(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            work = dest / '_work'
            work.mkdir()
            audio = work / 'original.wav'
            audio.write_bytes(b'wav')

            with patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'):
                fast_pipe = Pipeline(Config('src.mp4', dest, music_mode='fast'), Mock(), Mock(), Event())
            fast_pipe.dest, fast_pipe.work = dest, work
            def fake_ff(*args, cwd=None):
                Path(args[-1]).write_bytes(b'fast-bg')
            fast_pipe.ff = Mock(side_effect=fake_ff)
            fast_pipe.run_command = Mock(side_effect=AssertionError('fast mode must not invoke Demucs'))
            bg = fast_pipe.separate(audio)
            self.assertEqual(bg.read_bytes(), b'fast-bg')
            self.assertIn('stereotools', fast_pipe.ff.call_args.args[fast_pipe.ff.call_args.args.index('-af') + 1])

            with patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'):
                demucs_pipe = Pipeline(Config('src.mp4', dest, music_mode='demucs'), Mock(), Mock(), Event())
            demucs_pipe.dest, demucs_pipe.work = dest, work
            def fake_demucs(args, cwd=None):
                out_bg = work / 'stems' / 'htdemucs' / 'original' / 'no_vocals.wav'
                out_bg.parent.mkdir(parents=True, exist_ok=True)
                out_bg.write_bytes(b'demucs-bg')
            demucs_pipe.run_command = Mock(side_effect=fake_demucs)
            bg2 = demucs_pipe.separate(audio)
            self.assertEqual(bg2.read_bytes(), b'demucs-bg')
            cmd = demucs_pipe.run_command.call_args.args[0]
            self.assertIn('--shifts', cmd)
            self.assertIn('0', cmd)
            self.assertIn('--overlap', cmd)
            self.assertIn('0.1', cmd)

    def test_gpu_encoder_fallback_to_cpu_veryfast_on_encode_failure(self):
        import pipeline as pl
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            work = dest / '_work'
            work.mkdir()
            logs = []
            with patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'):
                pipe = Pipeline(Config('src.mp4', dest), logs.append, Mock(), Event())
            pipe.dest, pipe.work = dest, work
            calls = []

            def fake_render_mp4(filename, *args, cwd=None):
                calls.append(args)
                if 'h264_nvenc' in args:
                    raise RuntimeError('nvenc init failed')
                (dest / filename).write_bytes(b'mp4')

            pipe._render_mp4 = fake_render_mp4
            used_label, _ = pipe._encode_mp4(
                'video_vi_sub.mp4', 'in.mp4', 'mix.wav', 0, 'scale=1280:720', 2.0,
                'NVIDIA NVENC (GPU)', ['-c:v', 'h264_nvenc', '-pix_fmt', 'yuv420p'],
            )
            self.assertEqual(used_label, pl._CPU_VIDEO_ENCODER[0])
            self.assertEqual(len(calls), 2)
            self.assertIn('veryfast', calls[1])
            self.assertTrue(any('tự chuyển sang CPU' in m for m in logs))

    def test_transcribe_passes_cpu_threads_and_fast_beam_size(self):
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            model_dir = dest / 'model'
            model_dir.mkdir()
            with patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'):
                pipe = Pipeline(Config('src.mp4', dest, whisper='base'), Mock(), Mock(), Event())
            fake_seg = SimpleNamespace(start=0.1, end=0.9, text='你好')
            fake_model = Mock()
            fake_model.transcribe.return_value = ([fake_seg], None)
            fw = ModuleType('faster_whisper')
            fw.WhisperModel = Mock(return_value=fake_model)
            with patch.dict(sys.modules, {'faster_whisper': fw}), \
                    patch('pipeline._whisper_model_dir', return_value=model_dir):
                pipe.transcribe(dest / 'a.wav', 2.0)
            import pipeline as pl
            self.assertGreaterEqual(fw.WhisperModel.call_args.kwargs['cpu_threads'], 4)
            self.assertEqual(fake_model.transcribe.call_args.kwargs['beam_size'], 1)
            self.assertEqual(fake_model.transcribe.call_args.kwargs['initial_prompt'], pl.WHISPER_ZH_PROMPT)


class BigUpdateTranslationTests(unittest.TestCase):
    def test_3stage_analysis_vision_proofread_and_series_memory_across_episodes(self):
        import pipeline as pl

        with tempfile.TemporaryDirectory() as tmp, \
                patch.object(pl, 'DATA', Path(tmp) / 'data'), \
                patch('pipeline.model_environment'), \
                patch('pipeline.tool', return_value='unused'):
            dest1 = Path(tmp) / 'ep1'
            work1 = dest1 / '_work'
            work1.mkdir(parents=True)
            src_video = Path(tmp) / 'ep1.mp4'
            src_video.write_bytes(b'fake-mp4')
            (work1 / 'media.json').write_text(
                json.dumps({'source': str(src_video), 'title': 'Phàm Nhân Tu Tiên Tập 1'}),
                encoding='utf-8',
            )

            calls = []

            def fake_gemini(sys_p, usr_p, model, api_key, stop, log=None, **kw):
                calls.append((sys_p, usr_p, kw))
                if 'Hồ sơ kịch bản' in usr_p:
                    return json.dumps({
                        'summary': 'Hàn Lập gặp sư tôn để nhận công pháp tu luyện.',
                        'genre': 'Cổ trang / Tu tiên',
                        'characters': [
                            {'name': 'Hàn Lập', 'gender': 'Nam', 'role': 'Đệ tử', 'pronouns': 'xưng đệ tử với sư tôn, ta với người ngoài'},
                        ],
                        'pronoun_rules': ['Hàn Lập gọi Mặc đại phu là sư tôn'],
                        'glossary': {'韩立': 'Hàn Lập', '师尊': 'sư tôn'},
                        'asr_fixes': {'2': '师尊 (Whisper nghe nhầm 事情)'},
                    }, ensure_ascii=False), 'gemini-3.5-flash-lite'
                if 'Rà soát toàn bài' in usr_p:
                    return json.dumps({
                        'fixes': [
                            {'id': 3, 'vi': 'Đệ tử nhất định chăm chỉ tu luyện!'},
                            {'id': 4, 'vi': '还是中文不该用'},  # Untranslated Chinese must be ignored
                        ],
                    }, ensure_ascii=False), 'gemini-3.5-flash-lite'
                return json.dumps({
                    'items': [
                        {'id': 1, 'vi': 'Sư tôn, đệ tử Hàn Lập bái kiến.'},
                        {'id': 2, 'vi': 'Sư tôn có chuyện gì căn dặn?'},
                        {'id': 3, 'vi': 'Tôi chắc chắn sẽ cố gắng luyện tập.'},
                        {'id': 4, 'vi': 'Linh khí nơi này thật dồi dào.'},
                    ],
                    'glossary': {'灵气': 'linh khí'},
                }, ensure_ascii=False), 'gemini-3.5-flash-lite'

            fake_frames = [(1, b'\xff\xd8\xffframe1'), (3, b'\xff\xd8\xffframe3')]
            cfg = Config(
                str(src_video), dest1,
                translator='gemini', translator_api_key='AIzaTest',
                translator_style='ancient',
                translator_series='Phàm Nhân Tu Tiên',
                translator_context='Hàn Lập luôn gọi thầy là sư tôn',
                translator_vision=True,
                translator_proofread=True,
            )
            pipe = Pipeline(cfg, Mock(), Mock(), Event())
            pipe.dest, pipe.work = dest1, work1
            rows = [
                Segment(0.0, 2.0, '师尊，弟子韩立拜见。'),
                Segment(2.0, 4.0, '事情有什么吩咐？'),
                Segment(4.0, 6.0, '我一定会努力修炼的。'),
                Segment(6.0, 8.0, '这里的灵气真浓郁。'),
            ]
            with patch.object(pl, '_extract_segment_keyframes', return_value=fake_frames), \
                    patch.object(pl, '_call_gemini', side_effect=fake_gemini), \
                    patch.object(pipe.stop, 'wait', return_value=False):
                pipe.translate(rows)

            # 3 calls total: Stage 1 (with keyframes & low thinking), Stage 2 (all 4 lines in 1 call), Stage 3 (proofread)
            self.assertEqual(len(calls), 3)
            self.assertEqual(calls[0][2].get('images'), fake_frames)
            self.assertEqual(calls[0][2].get('thinking_level'), 'low')
            self.assertIn('Phàm Nhân Tu Tiên Tập 1', calls[0][1])
            self.assertIn('Hàn Lập gọi Mặc đại phu là sư tôn', calls[1][1])
            self.assertIn('asr_fixes', calls[1][1])
            self.assertEqual(rows[2].vi, 'Đệ tử nhất định chăm chỉ tu luyện!')
            self.assertEqual(rows[3].vi, 'Linh khí nơi này thật dồi dào.')
            self.assertTrue((work1 / 'script_bible.json').is_file())

            # Series memory persisted and reloaded for Episode 2
            self.assertEqual(pl.list_series_names(), ['Phàm Nhân Tu Tiên'])
            mem = pl.load_series_memory('phàm nhân tu tiên')
            self.assertEqual(mem['glossary']['韩立'], 'Hàn Lập')
            self.assertEqual(mem['glossary']['灵气'], 'linh khí')

            ep2_prompts = []

            def fake_gemini_ep2(sys_p, usr_p, model, api_key, stop, log=None, **kw):
                ep2_prompts.append(usr_p)
                if 'Hồ sơ kịch bản' in usr_p:
                    return '{"summary":"Tập 2"}', 'gemini-3.5-flash-lite'
                return json.dumps({
                    'items': [{'id': i, 'vi': f'Câu {i}'} for i in range(1, 5)],
                }), 'gemini-3.5-flash-lite'

            cfg2 = Config(
                str(src_video), Path(tmp) / 'ep2',
                translator='gemini', translator_api_key='AIzaTest',
                translator_style='ancient',
                translator_series='Phàm Nhân Tu Tiên',
                translator_vision=False,
                translator_proofread=False,
            )
            pipe2 = Pipeline(cfg2, Mock(), Mock(), Event())
            rows2 = [Segment(i * 1.5, (i + 1) * 1.5, f'第{i}句') for i in range(4)]
            with patch.object(pl, '_call_gemini', side_effect=fake_gemini_ep2), \
                    patch.object(pipe2.stop, 'wait', return_value=False):
                pipe2.translate(rows2)
            self.assertEqual(len(ep2_prompts), 2)
            self.assertIn('series_memory', ep2_prompts[0])
            self.assertIn('Hàn Lập', ep2_prompts[0])
            self.assertIn('Hàn Lập gọi Mặc đại phu là sư tôn', ep2_prompts[1])
            self.assertTrue(pl.delete_series_memory('Phàm Nhân Tu Tiên'))
            self.assertEqual(pl.list_series_names(), [])

    def test_keyframe_selection_and_gemini_vision_400_text_fallback(self):
        import pipeline as pl

        rows = [Segment(i * 1.0, i * 1.0 + 0.8, f'句{i}') for i in range(10)]
        self.assertEqual(pl._select_keyframe_indices(rows, max_frames=32), list(range(10)))
        long_rows = [Segment(i * 1.0, i * 1.0 + 0.5, f'句{i}') for i in range(60)]
        long_rows[30] = Segment(35.0, 36.0, '大间隔')
        picked = pl._select_keyframe_indices(long_rows, max_frames=12)
        self.assertEqual(len(picked), 12)
        self.assertEqual(picked[0], 0)
        self.assertEqual(picked[-1], 59)
        self.assertIn(30, picked)

        payloads = []

        def fake_post(url, payload, headers, stop, **kw):
            payloads.append(payload)
            if len(payloads) == 1:
                raise pl._HttpStatusError(400, 'Image not supported on this model')
            return {'candidates': [{'content': {'parts': [{'text': '{"summary":"OK"}'}]}}]}

        with patch.object(pl, '_http_post_json', side_effect=fake_post):
            text, _ = pl._call_gemini(
                'sys', 'usr', 'gemini-3.5-flash-lite', 'AIzaKey', Event(),
                images=[(1, b'\xff\xd8\xff\xe0jpg')], thinking_level='low',
            )
        self.assertEqual(text, '{"summary":"OK"}')
        self.assertEqual(len(payloads), 2)
        first_parts = payloads[0]['contents'][0]['parts']
        self.assertEqual(first_parts[1]['text'], '[Khung hình câu #1]')
        self.assertEqual(first_parts[2]['inlineData']['mimeType'], 'image/jpeg')
        self.assertEqual(payloads[0]['generationConfig']['thinkingConfig'], {'thinkingLevel': 'low'})
        # Second payload dropped inline images gracefully to text-only
        self.assertEqual(payloads[1]['contents'][0]['parts'], [{'text': 'usr'}])

    def test_demucs_vocals_fed_to_whisper_and_reused_without_double_separation(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch('pipeline.model_environment'), patch('pipeline.tool', return_value='unused'):
            dest = Path(tmp) / 'out'
            dest.mkdir()
            video = Path(tmp) / 'movie.mp4'
            video.write_bytes(b'mp4')
            cfg = Config(str(video), dest, keep_music=True, music_mode='demucs', burn=False)

            rec = Pipeline(cfg, Mock(), Mock(), Event())
            rec.probe = Mock(return_value={'streams': [
                {'codec_type': 'video', 'width': 1280, 'height': 720, 'index': 0, 'duration': '2.0'},
                {'codec_type': 'audio'},
            ]})
            rec.ff = Mock(side_effect=lambda *args, **kw: Path(args[-1]).write_bytes(b'wav'))

            def fake_separate(audio):
                stem_dir = rec.work / 'stems' / 'htdemucs' / audio.stem
                stem_dir.mkdir(parents=True, exist_ok=True)
                (stem_dir / 'vocals.wav').write_bytes(b'clean-vocals')
                bg = stem_dir / 'no_vocals.wav'
                bg.write_bytes(b'clean-bg')
                return bg

            rec.separate = Mock(side_effect=fake_separate)
            rec.transcribe = Mock(return_value=[Segment(0.1, 1.5, '你好')])
            rec.run_phase('recognize', dest)
            rec.separate.assert_called_once()
            self.assertEqual(rec.transcribe.call_args.args[0].name, 'vocals.wav')

            Pipeline.save_translated(dest, [Segment(0.1, 1.5, '你好', 'Xin chào')])
            ren = Pipeline(cfg, Mock(), Mock(), Event())
            ren.separate = Mock(side_effect=AssertionError('Demucs must not run twice'))
            ren.dub = Mock()
            ren.ff = Mock(side_effect=lambda *args, **kw: Path(args[-1]).write_bytes(b'out'))
            ren.run_phase('render', dest)
            ren.separate.assert_not_called()
            self.assertTrue((dest / 'background.wav').is_file())


if __name__=='__main__': unittest.main()
