import hashlib
import os
import shutil
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from threading import Event
from types import ModuleType, SimpleNamespace
from unittest.mock import Mock, patch

import pipeline
from app import App, run_batch, run_voice_preview
from pipeline import Cancelled, Config, Pipeline
from supervisor import VideoJob


class SelectionTests(unittest.TestCase):
    def test_invalid_settings_use_safe_defaults_without_dropping_other_options(self):
        with tempfile.TemporaryDirectory() as tmp, patch('pipeline.DATA', Path(tmp)):
            for key, speaker in [('removed', 0), (pipeline.DEFAULT_VOICE, 1), (pipeline.VOICES[2].key, 65),
                                 (None, None), (pipeline.VOICES[2].key, True)]:
                pipeline.save_settings(dict(voice=key, speaker_id=speaker, voice_speed=99, translator='marian'))
                saved = pipeline.load_settings()
                self.assertEqual((saved['voice'], saved['speaker_id'], saved['voice_speed']),
                                 (pipeline.DEFAULT_VOICE, 0, 1.0))
                self.assertEqual(saved['translator'], 'marian')

    def test_default_is_original_model(self):
        cfg = Config('clip', Path('.'))
        self.assertEqual((cfg.voice, cfg.speaker_id, cfg.voice_speed), ('vi_VN-vais1000-medium', 0, 1.0))
        self.assertEqual(pipeline.VOICES[0].filename, 'vi/vi_VN/vais1000/medium/vi_VN-vais1000-medium.onnx')

    def test_all_67_choices_and_invalid_ids(self):
        self.assertEqual([spec.speakers for spec in pipeline.VOICES], [1, 1, 65])
        for spec in pipeline.VOICES:
            for speaker in range(spec.speakers):
                self.assertEqual(pipeline.select_voice(spec.key, speaker), spec)
            for speaker in (-1, spec.speakers, True, None, '0', 0.0):
                with self.subTest(key=spec.key, speaker=speaker), self.assertRaises(ValueError):
                    Config('src', Path('.'), voice=spec.key, speaker_id=speaker)
        with self.assertRaises(ValueError):
            Config('src', Path('.'), voice='unknown')
        for bad_speed in (0.1, 3.0, True, 'fast', float('nan')):
            with self.subTest(speed=bad_speed), self.assertRaises(ValueError):
                Config('src', Path('.'), voice_speed=bad_speed)

    def test_batch_keeps_choice_for_every_video(self):
        key = pipeline.VOICES[2].key
        with patch('app.VideoJob') as job, patch('app.record'):
            job.return_value.run.return_value = Path('result')
            run_batch(['a', 'b'], dict(output=Path('.'), voice=key, speaker_id=64, voice_speed=1.1), Event(), Mock())
        self.assertEqual([(c.args[0].voice, c.args[0].speaker_id, c.args[0].voice_speed) for c in job.call_args_list],
                         [(key, 64, 1.1), (key, 64, 1.1)])

    def test_model_load_and_synthesis_use_selected_speaker_and_speed(self):
        api = Mock()
        with tempfile.TemporaryDirectory() as folder, patch('pipeline._voice_asset', side_effect=lambda n, *a: Path(n)), \
                patch('pipeline._piper', return_value=api), patch('pipeline.tool'), patch('pipeline.model_environment'):
            cfg = Config('src', Path(folder), voice='vi_VN-vivos-x_low', speaker_id=64, voice_speed=1.2)
            pipe = Pipeline(cfg, Mock(), Mock(), Event())
            model = api.PiperVoice.load.return_value
            model.config = SimpleNamespace(num_speakers=65, sample_rate=16000)
            def synth(text, output, syn_config):
                self.assertIs(syn_config, api.SynthesisConfig.return_value)
                output.setparams((1, 2, 16000, 0, 'NONE', ''))
                output.writeframes(b'\x01\x02' * 100)
            model.synthesize_wav.side_effect = synth
            voice = pipe.voice_model()
            self.assertTrue(api.PiperVoice.load.call_args.args[0].endswith('vi_VN-vivos-x_low.onnx'))
            pipe.synthesize(voice, 'Xin chào', Path(folder) / 'test.wav')
            api.SynthesisConfig.assert_called_once_with(speaker_id=64, length_scale=round(1.0 / 1.2, 4))

    def test_punctuation_only_produces_valid_empty_wav_but_preview_reports_it(self):
        model = Mock()
        model.config.sample_rate = 16000
        with tempfile.TemporaryDirectory() as directory, patch('pipeline._piper'), patch('pipeline.load_voice', return_value=model):
            output = Path(directory) / 'silent.wav'
            self.assertEqual(pipeline.synthesize_voice(model, 0, '...', output), 0)
            with wave.open(str(output), 'rb') as f:
                self.assertEqual(f.getnframes(), 0)
                self.assertEqual(f.getframerate(), 16000)
            with self.assertRaisesRegex(RuntimeError, 'không tạo được âm thanh'):
                pipeline.preview_voice(pipeline.DEFAULT_VOICE, 0, Path(directory), Mock())

    def test_incompatible_speaker_count_is_rejected(self):
        with patch('pipeline._voice_asset', return_value=Path('model')), patch('pipeline._piper') as api:
            api.return_value.PiperVoice.load.return_value.config = SimpleNamespace(num_speakers=1, sample_rate=16000)
            with self.assertRaisesRegex(RuntimeError, 'không khớp'):
                pipeline.load_voice(pipeline.VOICES[2].key, 12, Mock())


class CachedAssets(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / 'voice.onnx'
        self.checksum = hashlib.md5(b'voice data', usedforsecurity=False).hexdigest()
        self.hub = ModuleType('huggingface_hub')
        self.hub.constants = SimpleNamespace(HF_HUB_OFFLINE=False)
        self.hub.hf_hub_download = Mock(return_value=str(self.file))
        errors = ModuleType('huggingface_hub.errors')
        self.missing = errors.LocalEntryNotFoundError = type('Missing', (Exception,), {})
        modules = patch.dict(sys.modules, {'huggingface_hub': self.hub, 'huggingface_hub.errors': errors})
        modules.start()
        self.addCleanup(modules.stop)

    def asset(self):
        return pipeline._voice_asset('voice.onnx', self.checksum, Mock())

    def test_complete_cache_is_offline_and_uses_full_revision(self):
        self.file.write_bytes(b'voice data')
        self.hub.constants.HF_HUB_OFFLINE = True
        self.assertEqual(self.asset(), self.file)
        self.assertEqual(len(pipeline.VOICE_REVISION), 40)
        self.hub.hf_hub_download.assert_called_once_with(pipeline.VOICE_REPOSITORY, 'voice.onnx',
                                                         revision=pipeline.VOICE_REVISION, local_files_only=True)

    def test_missing_or_corrupt_offline_does_not_request_network(self):
        self.hub.constants.HF_HUB_OFFLINE = True
        self.file.write_bytes(b'corruption')
        self.hub.hf_hub_download.side_effect = [self.missing(), str(self.file)]
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, 'offline.*voice.onnx'):
                self.asset()
        self.assertTrue(all(c.kwargs['local_files_only'] for c in self.hub.hf_hub_download.call_args_list))

    def test_only_bad_file_needs_force_download(self):
        def download(repo, name, **kwargs):
            if not kwargs.get('local_files_only'):
                self.file.write_bytes(b'voice data')
            elif not self.file.exists():
                raise self.missing()
            return str(self.file)
        self.hub.hf_hub_download.side_effect = download
        self.assertEqual(self.asset(), self.file)
        self.assertFalse(self.hub.hf_hub_download.call_args.kwargs['force_download'])
        self.file.write_bytes(b'wrong data')
        self.assertEqual(self.asset(), self.file)
        self.assertTrue(self.hub.hf_hub_download.call_args.kwargs['force_download'])

    def test_unreadable_cache_path_returns_false_instead_of_crashing(self):
        self.assertFalse(pipeline._voice_matches(self.file.parent, self.checksum))

    def test_bad_redownload_never_reaches_piper(self):
        self.file.write_bytes(b'')
        with self.assertRaisesRegex(RuntimeError, 'không khớp'):
            self.asset()


class PreviewTests(unittest.TestCase):
    def test_playback_uses_same_choice_and_sample(self):
        sound = Mock(SND_FILENAME=1, SND_NODEFAULT=2)
        with tempfile.TemporaryDirectory() as folder, patch.dict(sys.modules, {'winsound': sound}), \
                patch('pipeline.load_voice') as load, patch('pipeline.synthesize_voice') as synth:
            spec = pipeline.VOICES[2]
            sample = Path(folder) / 'preview.wav'
            stage = Mock()
            pipeline.preview_voice(spec.key, 51, Path(folder), stage, speed=1.1)
            load.assert_called_once_with(spec.key, 51, stage)
            synth.assert_called_once_with(load.return_value, 51, pipeline.PREVIEW_TEXT, sample, speed=1.1)
            sound.PlaySound.assert_called_once_with(str(sample), 3)

    def test_preview_does_not_need_source_ffmpeg_or_history(self):
        events = []
        with patch('app.record') as record, patch('app.tool') as tool, patch('app.VideoJob') as job:
            run_voice_preview(Config('', Path('.')), Event(), events.append)
        job.return_value.preview_voice.assert_called_once()
        self.assertIn('Đã phát mẫu', events[-1][1])
        tool.assert_not_called()
        record.assert_not_called()
        self.assertNotIn('path', [kind for kind, _ in events])

    def test_stop_and_audio_failure_both_unlock_ui(self):
        for error, expected in [(Cancelled(), 'Đã dừng'), (RuntimeError('audio device'), 'thất bại')]:
            events = []
            with patch('app.VideoJob') as job:
                job.return_value.preview_voice.side_effect = error
                run_voice_preview(Config('', Path('.')), Event(), events.append)
            self.assertEqual(events[-1][0], 'done')
            self.assertIn(expected, events[-1][1])

    def test_preview_scratch_is_deleted_on_failure(self):
        job = VideoJob(Config('', Path('.')), Mock(), Mock(), Event(), Mock())
        with patch.object(job, '_execute', side_effect=RuntimeError('audio device')), self.assertRaises(RuntimeError):
            job.preview_voice()
        self.assertFalse(job.dest.exists())


@unittest.skipUnless(os.environ.get('DORA_TEST_TK') == '1', 'Needs a Tk desktop')
class VoiceWindowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings = patch('pipeline.DATA', Path(tmp.name))
        settings.start()
        self.addCleanup(settings.stop)
        checker = patch('app.check_for_update', return_value=None)
        checker.start()
        self.addCleanup(checker.stop)
        self.ui = App()
        self.ui.withdraw()
        self.ui.update_idletasks()
        self.addCleanup(lambda: self.ui.close())

    def test_switching_models_resets_and_disables_single_speaker(self):
        ui = self.ui
        self.assertEqual(ui._voice_options(), dict(voice=pipeline.DEFAULT_VOICE, speaker_id=0, voice_speed=1.0))
        self.assertTrue(ui.speaker_menu.instate(['disabled']))
        ui.voice_menu.current(2)
        ui.voice_menu.event_generate('<<ComboboxSelected>>')
        ui.update()
        self.assertEqual(len(ui.speaker_menu['values']), 65)
        self.assertTrue(ui.speaker_menu.instate(['readonly']))
        ui.speaker_menu.current(64)
        self.assertEqual(ui.speaker_menu.get(), '65')
        ui._select_provider('marian')
        ui._clear_placeholder()
        ui.sources.insert('end', 'first.mp4\nsecond.mp4')
        with patch('app.tool'):
            sources, opts = ui._video_options()
        self.assertEqual(len(sources), 2)
        self.assertEqual((opts['voice'], opts['speaker_id']), ('vi_VN-vivos-x_low', 64))
        ui.voice_menu.current(1)
        ui.voice_menu.event_generate('<<ComboboxSelected>>')
        ui.update()
        self.assertEqual(ui._voice_options(), dict(voice='vi_VN-25hours_single-low', speaker_id=0, voice_speed=1.0))
        self.assertTrue(ui.speaker_menu.instate(['disabled']))

    def test_selected_voice_and_speed_persist_immediately_and_survive_restart(self):
        ui = self.ui
        ui.voice_menu.current(2)
        ui.voice_menu.event_generate('<<ComboboxSelected>>')
        ui.speaker_menu.current(64)
        ui.speaker_menu.event_generate('<<ComboboxSelected>>')
        ui.speed_menu.current(4)
        ui.speed_menu.event_generate('<<ComboboxSelected>>')
        ui.update()
        ui._select_provider('marian')
        # Verify settings were already saved immediately without waiting for close()
        disk = pipeline.load_settings()
        self.assertEqual((disk['voice'], disk['speaker_id'], disk['voice_speed']),
                         (pipeline.VOICES[2].key, 64, pipeline.VOICE_SPEEDS[4]))
        ui.close()
        self.ui = App()
        self.ui.withdraw()
        self.assertEqual(self.ui._voice_options(),
                         {'voice': pipeline.VOICES[2].key, 'speaker_id': 64, 'voice_speed': pipeline.VOICE_SPEEDS[4]})
        self.assertEqual(self.ui.translator.get(), 'marian')
        self.assertTrue(self.ui.speaker_menu.instate(['readonly']))

    def test_small_window_keeps_voice_picker_and_stop_reachable(self):
        ui = self.ui
        ui.geometry('960x700+0+0')
        ui.deiconify()
        ui._switch_tab('dub')
        ui.update()
        for control in (ui.startbtn, ui.stopbtn, ui.updatebtn):
            self.assertTrue(control.winfo_ismapped(), control)
            self.assertGreater(control.winfo_width(), 35)
            self.assertLessEqual(control.winfo_rootx() + control.winfo_width(),
                                 ui.winfo_rootx() + ui.winfo_width() + 2)
            self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                 ui.winfo_rooty() + ui.winfo_height() + 2)

        ui._switch_tab('voice')
        ui.voice_menu.current(2)
        ui._voice_changed()
        ui.update()
        for control in (ui.voice_menu, ui.speaker_menu, ui.speed_menu, ui.listen_btn):
            self.assertTrue(control.winfo_ismapped(), control)
            self.assertGreater(control.winfo_width(), 35)
            self.assertLessEqual(control.winfo_rootx() + control.winfo_width(),
                                 ui.winfo_rootx() + ui.winfo_width() + 2)
            self.assertLessEqual(control.winfo_rooty() + control.winfo_height(),
                                 ui.winfo_rooty() + ui.winfo_height() + 2)
        canvas = ui.settings_canvas
        self.assertLessEqual(ui.listen_btn.winfo_rooty() + ui.listen_btn.winfo_height(),
                             canvas.winfo_rooty() + canvas.winfo_height())
        ui.speaker_menu.current(64)
        ui.speaker_menu.event_generate('<MouseWheel>', delta=-120)
        ui.update_idletasks()
        self.assertEqual(ui.speaker_menu.current(), 64)

    def test_cancel_blocks_late_update_prompt_until_ui_consumes_done(self):
        ui = self.ui
        def wait_for_cancel():
            if ui.stop.wait(2):
                raise Cancelled()
        with patch('app.VideoJob') as job, patch('app.messagebox.askyesno') as prompt:
            job.return_value.preview_voice.side_effect = wait_for_cancel
            ui.listen_btn.invoke()
            ui.cancel()
            ui.worker.join(timeout=3)
            self.assertFalse(ui.worker.is_alive())
            ui._on_update_checked(True, Mock(), None)
            ui.start(preview=True)
            job.return_value.preview_voice.assert_called_once()
            self.assertEqual(ui.updatebtn._state, 'disabled')
            ui.events.put(('update_checked', (True, Mock(), None)))
            ui.after(250, ui.quit)
            ui.mainloop()
            prompt.assert_not_called()
            self.assertIn('Đã dừng', ui.status.get())
            self.assertEqual(ui.updatebtn._state, 'normal')
            self.assertTrue(ui.listen_btn.instate(['!disabled']))
            self.assertTrue(ui.speaker_menu.instate(['disabled']))

    def test_thread_failure_unlocks_controls_for_retry(self):
        ui = self.ui
        with patch('app.threading.Thread') as thread, patch('app.messagebox.showerror') as show:
            thread.return_value.start.side_effect = RuntimeError('thread limit')
            ui.listen_btn.invoke()
            show.assert_called_once()
            self.assertFalse(ui._busy)
            self.assertTrue(ui.listen_btn.instate(['!disabled']))
            self.assertTrue(ui.voice_menu.instate(['readonly']))
            self.assertEqual(ui.updatebtn._state, 'normal')
            self.assertEqual(ui.startbtn._state, 'normal')

    def test_listen_without_source_preserves_last_video_and_reenables_controls(self):
        ui = self.ui
        ui.last = Path('previous')
        ui.progress.set(100)
        ui.voice_menu.current(2)
        ui._voice_changed()
        ui.speaker_menu.current(6)
        with patch('app.VideoJob') as job, patch('app.tool') as tool:
            ui.listen_btn.invoke()
            self.assertEqual(ui.startbtn._state, 'disabled')
            self.assertTrue(ui.voice_menu.instate(['disabled']))
            ui.worker.join(timeout=3)
            self.assertFalse(ui.worker.is_alive())
            ui.after(250, ui.quit)
            ui.mainloop()
            self.assertEqual(ui.startbtn._state, 'normal')
            self.assertTrue(ui.listen_btn.instate(['!disabled']))
            self.assertTrue(ui.speaker_menu.instate(['readonly']))
            self.assertEqual(ui.last, Path('previous'))
            self.assertEqual(ui.progress.get(), 100)
            self.assertEqual(job.call_args.args[0].speaker_id, 6)
            job.return_value.preview_voice.assert_called_once()
            tool.assert_not_called()

    def test_switching_to_edge_fpt_viettel_and_persisting_across_restart(self):
        ui = self.ui
        ui._select_tts_provider('edge')
        ui.update_idletasks()
        self.assertEqual(ui._speaker_hdr_var.get(), 'Cao độ')
        self.assertTrue(ui.speaker_menu.instate(['readonly']))
        ui.voice_menu.current(1)
        ui.voice_menu.event_generate('<<ComboboxSelected>>')
        ui.speaker_menu.current(4)  # +10Hz
        ui.speaker_menu.event_generate('<<ComboboxSelected>>')
        ui.update()
        edge_opts = ui._voice_options()
        self.assertEqual(edge_opts['tts_provider'], 'edge')
        self.assertEqual(edge_opts['tts_voice'], 'vi-VN-NamMinhNeural')
        self.assertEqual(edge_opts['tts_pitch'], 10)

        ui._select_tts_provider('fpt')
        ui.update_idletasks()
        self.assertTrue(ui.speaker_menu.instate(['disabled']))
        with self.assertRaisesRegex(ValueError, 'FPT.AI'):
            ui._voice_options()
        ui.tts_api_key.set('fpt-secret-123')
        ui.voice_menu.current(1)  # leminh
        ui._voice_changed()
        self.assertEqual(ui._voice_options()['tts_voice'], 'leminh')
        self.assertEqual(ui._voice_options()['tts_api_key'], 'fpt-secret-123')

        ui._select_tts_provider('viettel')
        ui.update_idletasks()
        self.assertEqual(len(ui.voice_menu['values']), len(pipeline.VIETTEL_VOICES))
        ui.tts_api_key.set('vt-token-xyz')
        ui.voice_menu.current(3)  # hn-thanhtung
        ui._voice_changed()
        ui.close()

        self.ui = App()
        self.ui.withdraw()
        self.assertEqual(self.ui._active_tts_provider, 'viettel')
        opts = self.ui._voice_options()
        self.assertEqual(opts['tts_provider'], 'viettel')
        self.assertEqual(opts['tts_voice'], 'hn-thanhtung')
        self.assertEqual(opts['tts_api_key'], 'vt-token-xyz')
        self.ui._select_tts_provider('fpt')
        self.assertEqual(self.ui.tts_api_key.get(), 'fpt-secret-123')
        self.ui._select_tts_provider('edge')
        self.assertEqual(self.ui._voice_options()['tts_pitch'], 10)

    def test_big_update_ui_defaults_persistence_and_subtitle_review_dialog(self):
        import json
        ui = self.ui
        self.assertFalse(ui.review_subtitles.get())
        self.assertTrue(ui.translator_vision.get())
        self.assertTrue(ui.translator_proofread.get())

        ui._select_style('ancient')
        ui.translator_series.set('Đấu Phá Thương Khung')
        ui.translator_context.set('Tiêu Viêm gọi Dược Lão là sư phụ')
        ui.translator_vision.set(False)
        ui.review_subtitles.set(True)
        ui._persist_settings()
        ui.close()

        self.ui = App()
        self.ui.withdraw()
        self.assertEqual(self.ui.translator_style.get(), 'ancient')
        self.assertEqual(self.ui.translator_series.get(), 'Đấu Phá Thương Khung')
        self.assertEqual(self.ui.translator_context.get(), 'Tiêu Viêm gọi Dược Lão là sư phụ')
        self.assertFalse(self.ui.translator_vision.get())
        self.assertTrue(self.ui.review_subtitles.get())

        # Test bilingual Subtitle Review Dialog loads transcript, edits, and saves back cleanly
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            work = dest / '_work'
            work.mkdir()
            rows = [
                pipeline.Segment(0.0, 2.0, '师父你好', 'Tôi chào thầy'),
                pipeline.Segment(2.0, 4.0, '我来修炼', 'Tôi tới tu luyện'),
            ]
            pipeline.Pipeline.save_translated(dest, rows)
            (work / 'script_bible.json').write_text(
                json.dumps({'summary': 'Cổ trang', 'pronoun_rules': ['Xưng con - thầy']}, ensure_ascii=False),
                encoding='utf-8',
            )
            done_evt = Event()
            result = {'approved': False}
            self.ui._open_subtitle_review_dialog(dest, 1, 1, done_evt, result)
            self.ui.update()
            win = self.ui._review_win
            self.assertIsNotNone(win)
            # Find the Entry / Text / ModernButton widgets inside the review dialog
            text_widgets = []
            buttons = {}
            entries = []

            def walk(widget):
                for child in widget.winfo_children():
                    if child.winfo_class() == 'Text':
                        text_widgets.append(child)
                    elif child.winfo_class() == 'Entry':
                        entries.append(child)
                    elif hasattr(child, '_text') and hasattr(child, 'invoke'):
                        buttons[child._text] = child
                    walk(child)

            walk(win)
            self.assertEqual(len(entries), 2)
            entries[0].insert(0, 'Tôi')
            entries[1].insert(0, 'Đệ tử')
            buttons['Thay tất cả'].invoke()
            self.ui.update()
            buttons['▶  Tiếp tục lồng tiếng & Xuất video'].invoke()
            self.ui.update()

            self.assertTrue(done_evt.is_set())
            self.assertTrue(result['approved'])
            updated = pipeline.Pipeline._read_rows(dest / 'transcript.json')
            self.assertEqual([r.vi for r in updated], ['Đệ tử chào thầy', 'Đệ tử tới tu luyện'])
            srt_text = (dest / 'subtitle_vi.srt').read_text(encoding='utf-8-sig')
            self.assertIn('Đệ tử chào thầy', srt_text)
            self.assertIn('Đệ tử tới tu luyện', srt_text)

    def test_text_to_video_tab_script_import_generation_and_persistence(self):
        import t2v
        ui = self.ui
        ui._switch_tab('t2v')
        ui.update_idletasks()
        self.assertEqual(ui._active_tab, 't2v')

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            # 1. Import sample .txt prompt -> populates characters & 3 cards
            sample_txt = tmp_dir / 'sample.txt'
            sample_txt.write_text(t2v.SAMPLE_PROMPT_TEMPLATE, encoding='utf-8')
            ui.t2v_import_txt(sample_txt)
            ui.update_idletasks()
            self.assertEqual(len(ui._t2v_scenes), 3)
            self.assertIn('golden retriever puppy', ui._t2v_get_characters())

            # 2. Save & reload project JSON (including burn_subtitles & orig_audio_vol)
            ui.t2v_prefix.set('Cinematic 4K')
            ui.t2v_burn_sub.set(False)
            ui.t2v_orig_vol.set('40%')
            ui._select_t2v_provider('pollinations')
            proj_path = tmp_dir / 'storyboard.dora.json'
            ui.t2v_save_project(proj_path)
            ui._t2v_scenes = []
            ui._t2v_render_cards()
            ui.t2v_load_project(proj_path)
            self.assertEqual(len(ui._t2v_scenes), 3)
            self.assertEqual(ui.t2v_prefix.get(), 'Cinematic 4K')
            self.assertFalse(ui.t2v_burn_sub.get())
            self.assertEqual(ui.t2v_orig_vol.get(), '40%')

            # 3. YouTube link -> read script -> split storyboard via worker thread
            ui._select_provider('gemini')
            ui.translator_api_key.set('fake-gem-key')
            ui.t2v_source_url.set('https://www.youtube.com/watch?v=test1234567')
            ai_scenes = [
                t2v.SceneCard(title='SCENE 1: Rừng trúc', prompt='Misty bamboo forest', narration='Khu rừng trúc'),
                t2v.SceneCard(title='SCENE 2: Xuất kiếm', prompt='Glowing blue sword', narration='Ánh kiếm xanh'),
            ]
            with patch('app.extract_script_from_source', return_value=('Phim Tu Tiên', 'Kịch bản mẫu')), \
                    patch('app.generate_storyboard_from_script', return_value=('Hero in white robes', ai_scenes)):
                ui.t2v_read_script()
                ui._t2v_worker.join(timeout=3)
                ui._drain_t2v_events()
                ui.update_idletasks()
            self.assertEqual(len(ui._t2v_scenes), 2)
            self.assertEqual(ui._t2v_get_characters(), 'Hero in white robes')

            # 4. Run batch video generation + auto merge via merge_storyboard_video
            ui.t2v_output.set(str(tmp_dir))
            ui.t2v_auto_merge.set(True)
            def fake_merge(scenes_arg, out, **kw):
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(b'merged')
                return {'video': out, 'srt': None, 'duration': 12.0, 'scene_count': len(scenes_arg)}

            with patch('app.generate_scene_video', side_effect=lambda card, dst, **kw: (dst.write_bytes(b'clip'), dst)[1]), \
                    patch('app.merge_storyboard_video', side_effect=fake_merge) as merge_mock:
                ui.t2v_run_all()
                ui._t2v_worker.join(timeout=3)
                ui._drain_t2v_events()
                ui.update_idletasks()
            self.assertTrue(all(s.status == '✓ Hoàn tất' for s in ui._t2v_scenes))
            self.assertIsNotNone(ui._t2v_last_merged)
            self.assertTrue(ui._t2v_last_merged.is_file())
            merge_mock.assert_called_once()
            self.assertFalse(merge_mock.call_args.kwargs['burn_subtitles'])
            self.assertAlmostEqual(merge_mock.call_args.kwargs['orig_audio_vol'], 0.4, places=2)

        # 5. Settings persist across restart & switching back to dub keeps layout intact
        ui._switch_tab('dub')
        ui.close()
        self.ui = App()
        self.ui.withdraw()
        self.assertEqual(self.ui._t2v_active_provider, 'pollinations')
        self.assertEqual(self.ui.t2v_prefix.get(), 'Cinematic 4K')
        self.assertFalse(self.ui.t2v_burn_sub.get())
        self.assertEqual(self.ui.t2v_orig_vol.get(), '40%')

    def test_text_to_video_zero_cost_muse_bridge_hybrid_and_layout_fit(self):
        import t2v
        ui = self.ui
        ui.deiconify()
        ui.geometry('960x700+0+0')
        ui._switch_tab('t2v')
        ui.update()
        try:
            # Verify Storyboard toolbar buttons fit cleanly inside 960px minimum width
            win_right = ui.winfo_rootx() + ui.winfo_width()
            for widget in (ui.t2v_merge_btn, ui.t2v_run_btn, ui.t2v_import_clips_btn, ui._t2v_proj_btn):
                self.assertGreater(widget.winfo_width(), 10)
                self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(), win_right + 2)
            # Verify Video AI & Post-production controls fit inside AI -> Video AI sub-tab
            ui._switch_tab('ai')
            ui._select_ai_subtab('t2v')
            ui.update()
            for widget in (*ui._t2v_provider_pills.values(), ui.t2v_vol_combo):
                self.assertGreater(widget.winfo_width(), 10)
                self.assertLessEqual(widget.winfo_rootx() + widget.winfo_width(), win_right + 2)
            ui._switch_tab('t2v')
            ui.update()
        finally:
            ui.withdraw()

        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            ui._t2v_set_characters('Young swordsman in white robes')
            ui.t2v_prefix.set('Cinematic 4K')
            ui._t2v_scenes = [
                t2v.SceneCard(title='SCENE 1: Mở đầu', prompt='Hero on misty mountain peak', narration='Trên đỉnh núi mây phủ.'),
                t2v.SceneCard(title='SCENE 2: Xuất kiếm', prompt='Glowing azure sword slash', narration='Ánh kiếm xanh lóe sáng.'),
            ]
            ui._t2v_render_cards()
            ui.update_idletasks()

            # 1. Per-card Copy produces clean prompt without VOICE or Vietnamese narration
            copied = ui._t2v_copy_card_prompt(0)
            self.assertIn('Cinematic 4K', copied)
            self.assertIn('white robes', copied)
            self.assertIn('misty mountain peak', copied)
            self.assertNotIn('VOICE:', copied)
            self.assertNotIn('đỉnh núi', copied)

            # 2. Clean prompt export writes clean .txt without VOICE lines
            clean_txt = tmp_dir / 'clean_muse.txt'
            exported = ui.t2v_export_clean_prompts(clean_txt)
            self.assertTrue(clean_txt.is_file())
            self.assertIn('misty mountain peak', exported)
            self.assertNotIn('VOICE:', exported)
            self.assertNotIn('Ánh kiếm', exported)

            # 3. Batch import downloaded clips (out of order) -> auto-assigned to Scene 1 & Scene 2
            c1 = tmp_dir / 'scene_1.mp4'
            c2 = tmp_dir / 'scene_2.mp4'
            c1.write_bytes(b'muse-clip-1')
            c2.write_bytes(b'muse-clip-2')
            ui.t2v_import_clips([c2, c1])
            ui.update_idletasks()
            self.assertEqual(Path(ui._t2v_scenes[0].video_path), c1.resolve())
            self.assertEqual(Path(ui._t2v_scenes[1].video_path), c2.resolve())
            self.assertIn('(2/2)', ui.t2v_merge_btn._text)

            # 4. Per-card Clip replacement
            c2_new = tmp_dir / 'flow_scene_2_v2.mp4'
            c2_new.write_bytes(b'flow-clip-2')
            ui._t2v_pick_card_clip(1, c2_new)
            self.assertEqual(Path(ui._t2v_scenes[1].video_path), c2_new.resolve())

            # 5. Direct Merge & Export MP4 uses merge_storyboard_video with burn_subtitles & orig_audio_vol
            ui.t2v_output.set(str(tmp_dir))
            ui.t2v_burn_sub.set(True)
            ui.t2v_orig_vol.set('25%')
            ui.t2v_add_narration.set(True)
            def fake_merge(scenes_arg, out, **kw):
                out.parent.mkdir(parents=True, exist_ok=True)
                out.write_bytes(b'final-mp4')
                srt = out.parent / 'subtitle_vi.srt'
                srt.write_text('1\n00:00:00,000 --> 00:00:02,000\nTest\n', encoding='utf-8-sig')
                return {'video': out, 'srt': srt, 'duration': 8.0, 'scene_count': len(scenes_arg)}

            with patch('app.merge_storyboard_video', side_effect=fake_merge) as merge_m:
                ui.t2v_merge_now()
                ui._t2v_worker.join(timeout=3)
                ui._drain_t2v_events()
                ui.update_idletasks()
            merge_m.assert_called_once()
            self.assertTrue(merge_m.call_args.kwargs['burn_subtitles'])
            self.assertAlmostEqual(merge_m.call_args.kwargs['orig_audio_vol'], 0.25, places=2)
            self.assertTrue(ui._t2v_last_merged.is_file())

            # 6. Hybrid mode: Scene 1 keeps muse.ai clip; Scene 2 missing -> only Scene 2 generated!
            ui._t2v_scenes[1].video_path = ''
            ui._t2v_scenes[1].status = 'Chưa chạy'
            ui._select_t2v_provider('pollinations')
            ui.t2v_auto_merge.set(True)
            generated_titles = []
            def fake_gen(card, dst, **kw):
                generated_titles.append(card.title)
                dst.write_bytes(b'pollinations-clip-2')
                return dst

            with patch('app.messagebox.askyesno', return_value=True), \
                    patch('app.generate_scene_video', side_effect=fake_gen), \
                    patch('app.merge_storyboard_video', side_effect=fake_merge) as merge_h:
                ui.t2v_run_all()
                ui._t2v_worker.join(timeout=3)
                ui._drain_t2v_events()
                ui.update_idletasks()
            self.assertEqual(generated_titles, ['SCENE 2: Xuất kiếm'])
            self.assertEqual(Path(ui._t2v_scenes[0].video_path), c1.resolve())
            merge_h.assert_called_once()

            # 7. Guide modal opens & closes cleanly without errors
            ui.t2v_show_guide()
            ui.update_idletasks()
            guides = [w for w in ui.winfo_children() if w.winfo_class() == 'Toplevel']
            self.assertTrue(guides)
            for g in guides:
                g.destroy()

    @unittest.skipUnless(shutil.which('ffmpeg'), 'Needs system ffmpeg')
    def test_clone_voice_ui_import_mode_persistence_delete_and_small_window_fit(self):
        import subprocess
        ffmpeg = shutil.which('ffmpeg')
        ui = self.ui
        ui.deiconify()
        ui.geometry('960x700+0+0')
        ui._switch_tab('voice')
        ui._select_tts_provider('vieneu')
        ui.update()
        try:
            win_right = ui.winfo_rootx() + ui.winfo_width()
            for pill in ui._tts_pills.values():
                self.assertGreater(pill.winfo_width(), 20)
                self.assertLessEqual(pill.winfo_rootx() + pill.winfo_width(), win_right + 2)
            for btn in (ui._import_clone_btn, ui._rec_clone_btn, ui._del_clone_btn):
                self.assertGreater(btn.winfo_width(), 20)
                self.assertLessEqual(btn.winfo_rootx() + btn.winfo_width(), win_right + 2)
            # Preset selected initially -> Delete button disabled
            self.assertEqual(ui._del_clone_btn._state, 'disabled')
        finally:
            ui.withdraw()

        with tempfile.TemporaryDirectory() as tmp:
            sample_wav = Path(tmp) / 'giong_mau.wav'
            subprocess.run(
                [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                 '-f', 'lavfi', '-i', 'sine=frequency=320:duration=3.5',
                 '-ac', '1', '-ar', '44100', '-c:a', 'pcm_s16le', str(sample_wav)],
                check=True,
            )
            with patch('pipeline.tool', return_value=ffmpeg), \
                    patch('app.messagebox.showerror', side_effect=lambda title, msg, **kw: self.fail(f'{title}: {msg}')):
                ui._import_custom_voice(sample_wav, name='Giọng Anh An')
            ui.update_idletasks()
            opts = ui._voice_options()
            self.assertEqual(opts['tts_provider'], 'vieneu')
            self.assertTrue(opts['tts_voice'].startswith('clone:'))
            self.assertEqual(opts['vieneu_mode'], 'v3turbo')
            self.assertEqual(ui._del_clone_btn._state, 'normal')
            saved_voice_id = opts['tts_voice']

            # Switch mode to v3nano, persist across restart
            ui.speaker_menu.current(1)
            ui._speaker_or_pitch_changed()
            self.assertEqual(ui._voice_options()['vieneu_mode'], 'v3nano')

            ui.close()
            self.ui = App()
            self.ui.withdraw()
            self.assertEqual(self.ui._active_tts_provider, 'vieneu')
            reloaded = self.ui._voice_options()
            self.assertEqual(reloaded['tts_voice'], saved_voice_id)
            self.assertEqual(reloaded['vieneu_mode'], 'v3nano')
            self.assertEqual(self.ui._del_clone_btn._state, 'normal')

            # Mic recording modal opens & closes cleanly without leaking resources
            self.ui._record_custom_voice_dialog()
            self.ui.update_idletasks()
            dialogs = [w for w in self.ui.winfo_children() if w.winfo_class() == 'Toplevel']
            self.assertTrue(dialogs)
            for dlg in dialogs:
                dlg.destroy()

            # Deleting selected cloned voice falls back cleanly to built-in preset
            with patch('app.messagebox.askyesno', return_value=True):
                self.ui._delete_selected_custom_voice()
            self.ui.update_idletasks()
            after_del = self.ui._voice_options()
            self.assertTrue(after_del['tts_voice'].startswith('preset:'))
            self.assertEqual(self.ui._del_clone_btn._state, 'disabled')

    def test_sidebar_navigation_presets_log_drawer_and_embedded_library(self):
        import app as app_mod
        ui = self.ui
        ui.deiconify()
        ui.geometry('960x700+0+0')
        try:
            # 1. All 5 sidebar pages switch exclusively & fit within 960x700
            for page_key in app_mod.NAV_PAGES:
                ui._switch_tab(page_key)
                ui.update()
                self.assertEqual(ui._active_tab, page_key)
                for k, frame in ui._page_frames.items():
                    self.assertEqual(bool(frame.winfo_ismapped()), k == page_key)

            # 2. Smart presets update Whisper / Music / Review settings & sync quick selector
            ui._switch_tab('ai')
            ui._apply_preset('fast')
            self.assertEqual(ui.whisper.get(), 'base')
            self.assertEqual(ui.music_mode.get(), 'fast')
            self.assertFalse(ui.review_subtitles.get())
            ui._apply_preset('max')
            self.assertEqual(ui.whisper.get(), 'medium')
            self.assertEqual(ui.music_mode.get(), 'demucs')
            self.assertTrue(ui.review_subtitles.get())
            ui._apply_preset('balanced')
            self.assertEqual(ui.whisper.get(), 'small')
            self.assertFalse(ui.review_subtitles.get())

            # 3. Collapsible technical log drawer starts collapsed and auto-opens on error
            ui._switch_tab('dub')
            ui.update()
            self.assertFalse(ui._log_open)
            self.assertFalse(ui._log_drawer.winfo_ismapped())
            ui.append('Lỗi: thử nghiệm tự mở nhật ký')
            ui.update()
            self.assertTrue(ui._log_open)
            self.assertTrue(ui._log_drawer.winfo_ismapped())
            ui._toggle_log_drawer()
            self.assertFalse(ui._log_open)

            # 4. Embedded Library & History loads and filters rows cleanly
            with tempfile.TemporaryDirectory() as hist_tmp, patch('app.DATA', Path(hist_tmp)):
                app_mod.record('https://youtube.com/watch?v=alpha', 'Hoàn tất', hist_tmp)
                app_mod.record('https://v.douyin.com/beta', 'Hoàn tất', hist_tmp)
                ui._switch_tab('library')
                ui.update()
                self.assertEqual(len(ui._history_tree.get_children()), 2)
                ui._history_search_var.set('douyin')
                ui.update()
                self.assertEqual(len(ui._history_tree.get_children()), 1)
                win_right = ui.winfo_rootx() + ui.winfo_width()
                self.assertLessEqual(
                    ui._history_tree.winfo_rootx() + ui._history_tree.winfo_width(),
                    win_right + 2,
                )
        finally:
            ui.withdraw()


class OnlineTtsTests(unittest.TestCase):
    @staticmethod
    def _sample_wav_bytes(sample_rate: int = 24000, frames: int = 240) -> bytes:
        import io
        buf = io.BytesIO()
        with wave.open(buf, 'wb') as wf:
            wf.setparams((1, 2, sample_rate, 0, 'NONE', ''))
            wf.writeframes(b'\x01\x02' * frames)
        return buf.getvalue()

    def test_edge_tts_uses_rate_pitch_and_handles_punctuation(self):
        wav_bytes = self._sample_wav_bytes()
        calls = []

        class FakeCommunicate:
            def __init__(self, text, *, voice, rate, pitch):
                calls.append((text, voice, rate, pitch))

            def save_sync(self, dest):
                Path(dest).write_bytes(wav_bytes)

        fake_mod = ModuleType('edge_tts')
        fake_mod.Communicate = FakeCommunicate
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, {'edge_tts': fake_mod}):
            out = Path(tmp) / 'edge.wav'
            nframes = pipeline.synthesize_online_voice(
                'edge', 'vi-VN-NamMinhNeural', 'Xin chào cả nhà!', out,
                speed=1.1, pitch=5,
            )
            self.assertEqual(nframes, 240)
            self.assertEqual(calls, [('Xin chào cả nhà!', 'vi-VN-NamMinhNeural', '+10%', '+5Hz')])

            silent = Path(tmp) / 'punct.wav'
            self.assertEqual(pipeline.synthesize_online_voice('edge', 'vi-VN-HoaiMyNeural', '...', silent), 0)
            self.assertEqual(len(calls), 1)

            # Stray Chinese characters, emojis, and [tags] are stripped before calling Edge TTS.
            mixed = Path(tmp) / 'mixed.wav'
            self.assertEqual(
                pipeline.synthesize_online_voice('edge', 'vi-VN-HoaiMyNeural', '[nhạc] Xin chào 哈哈哈 😀!', mixed),
                240,
            )
            self.assertEqual(calls[-1][0], 'Xin chào !')

            # Plain NoAudioReceived retries with strict text, and skips single unpronounceable segment in dubbing.
            class NoAudioReceived(Exception):
                pass

            class ConnectionClosedBeforeAudio(NoAudioReceived):
                pass

            seen_texts = []

            class StrictFallbackComm:
                def __init__(self, text, *, voice, rate, pitch):
                    seen_texts.append(text)
                    self._text = text

                def save_sync(self, dest):
                    if '@' in self._text:
                        raise NoAudioReceived('The service finished without audio')
                    Path(dest).write_bytes(wav_bytes)

            fake_mod.Communicate = StrictFallbackComm
            out_strict = Path(tmp) / 'strict.wav'
            self.assertEqual(
                pipeline.synthesize_online_voice('edge', 'vi-VN-HoaiMyNeural', 'Chào @bạn!', out_strict, allow_skip=True),
                240,
            )
            self.assertEqual(seen_texts, ['Chào @bạn!', 'Chào bạn!'])

            class AlwaysNoAudioComm:
                def __init__(self, *a, **kw):
                    pass

                def save_sync(self, dest):
                    raise NoAudioReceived('No audio')

            fake_mod.Communicate = AlwaysNoAudioComm
            self.assertEqual(
                pipeline.synthesize_online_voice('edge', 'vi-VN-HoaiMyNeural', 'Câu lỗi', Path(tmp) / 'skip.wav', allow_skip=True),
                0,
            )

            class AlwaysDroppedComm:
                def __init__(self, *a, **kw):
                    pass

                def save_sync(self, dest):
                    raise ConnectionClosedBeforeAudio('The service closed the connection before sending any audio')

            fake_mod.Communicate = AlwaysDroppedComm
            with patch('pipeline.time.sleep'):
                with self.assertRaisesRegex(RuntimeError, 'Nam Minh'):
                    pipeline.synthesize_online_voice('edge', 'vi-VN-HoaiMyNeural', 'Xin chào', Path(tmp) / 'drop.wav')

    def test_fpt_tts_pads_short_text_and_polls_async_url(self):
        import io
        import json
        from urllib.error import HTTPError

        wav_bytes = self._sample_wav_bytes()
        reqs = []
        poll_count = {'n': 0}

        class FakeResp:
            def __init__(self, body: bytes, ctype: str = 'application/json'):
                self._body = body
                self.headers = {'Content-Type': ctype}

            def read(self):
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=30):
            reqs.append((req.full_url, dict(req.header_items()), req.data))
            if 'api.fpt.ai' in req.full_url:
                return FakeResp(json.dumps({'error': 0, 'async': 'https://cdn.example/fpt.mp3'}).encode('utf-8'))
            poll_count['n'] += 1
            if poll_count['n'] == 1:
                raise HTTPError(req.full_url, 404, 'Not Found', {}, io.BytesIO(b''))
            return FakeResp(wav_bytes, 'audio/wav')

        with tempfile.TemporaryDirectory() as tmp, patch('pipeline.urlopen', side_effect=fake_urlopen), \
                patch('pipeline.time.sleep'):
            out = Path(tmp) / 'fpt.wav'
            frames = pipeline.synthesize_online_voice(
                'fpt', 'banmai', 'Ừ', out, speed=1.2, api_key='fpt-key-1',
            )
            self.assertEqual(frames, 240)
            self.assertEqual(reqs[0][0], 'https://api.fpt.ai/hmi/tts/v5')
            self.assertEqual(reqs[0][2].decode('utf-8'), 'Ừ...')
            hdrs = {k.lower(): v for k, v in reqs[0][1].items()}
            self.assertEqual(hdrs['voice'], 'banmai')
            self.assertEqual(hdrs['speed'], '2')
            self.assertEqual(poll_count['n'], 2)

    def test_viettel_tts_returns_wav_and_reports_json_error(self):
        import json

        wav_bytes = self._sample_wav_bytes()
        captured = []

        class FakeResp:
            def __init__(self, body: bytes, ctype: str):
                self._body = body
                self.headers = {'Content-Type': ctype}

            def read(self):
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_ok(req, timeout=35):
            captured.append(json.loads(req.data.decode('utf-8')))
            return FakeResp(wav_bytes, 'audio/wav')

        with tempfile.TemporaryDirectory() as tmp, patch('pipeline.urlopen', side_effect=fake_ok):
            out = Path(tmp) / 'vt.wav'
            frames = pipeline.synthesize_online_voice(
                'viettel', 'hcm-diemmy', 'Xin chào Việt Nam', out, speed=1.2, api_key='vt-tok',
            )
            self.assertEqual(frames, 240)
            self.assertEqual(captured[0]['voice'], 'hcm-diemmy')
            self.assertEqual(captured[0]['token'], 'vt-tok')
            self.assertEqual(captured[0]['tts_return_option'], 2)

        def fake_json_err(req, timeout=35):
            return FakeResp(json.dumps({'code': 401, 'vi_message': 'Token hết hạn'}).encode('utf-8'), 'application/json')

        with tempfile.TemporaryDirectory() as tmp, patch('pipeline.urlopen', side_effect=fake_json_err):
            with self.assertRaisesRegex(RuntimeError, 'Token hết hạn'):
                pipeline.synthesize_online_voice(
                    'viettel', 'hn-quynhanh', 'Thử nghiệm', Path(tmp) / 'vt2.wav', api_key='bad',
                )

    def test_supervisor_scopes_tts_api_key_only_to_render_and_preview(self):
        seen_envs = []

        class FakeProc:
            def __init__(self, env):
                seen_envs.append(env)
                self.stdin = Mock()
                self.stdin.__enter__ = Mock(return_value=self.stdin)
                self.stdin.__exit__ = Mock(return_value=False)

            def poll(self):
                return 0

            def wait(self, timeout=None):
                return 0

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Config(
                'src', Path(tmp),
                translator='gemini', translator_api_key='tr-secret',
                tts_provider='fpt', tts_voice='banmai', tts_api_key='tts-secret',
            )
            job = VideoJob(cfg, Mock(), Mock(), Event(), Mock())
            job.dest = Path(tmp)
            with patch('supervisor.subprocess.Popen', side_effect=lambda cmd, env, **kw: FakeProc(env)), \
                    patch.object(job, '_watch'), patch('supervisor._windows_job', return_value=None):
                job._execute(('recognize', 'translate', 'render', 'voice_preview'), 60)

        self.assertEqual(len(seen_envs), 4)
        for env in seen_envs:
            self.assertNotIn('tts-secret', env['DORA_VIDEO_CONFIG'])
            self.assertNotIn('tr-secret', env['DORA_VIDEO_CONFIG'])
        self.assertNotIn('DORA_TTS_API_KEY', seen_envs[0])
        self.assertNotIn('DORA_TTS_API_KEY', seen_envs[1])
        self.assertEqual(seen_envs[2]['DORA_TTS_API_KEY'], 'tts-secret')
        self.assertEqual(seen_envs[3]['DORA_TTS_API_KEY'], 'tts-secret')
        self.assertEqual(seen_envs[1]['DORA_TRANSLATOR_API_KEY'], 'tr-secret')
        self.assertNotIn('DORA_TRANSLATOR_API_KEY', seen_envs[2])

    def test_edge_voice_failover_switches_to_multilingual_and_remembers_working_voice(self):
        import sys
        import types

        wav_bytes = self._sample_wav_bytes()
        called_voices = []

        class ConnectionClosedBeforeAudio(Exception):
            pass

        class FailHoaiMyComm:
            def __init__(self, text, voice, rate='+0%', pitch='+0Hz', **kw):
                called_voices.append(voice)
                self._voice = voice

            def save_sync(self, dest):
                if self._voice == 'vi-VN-HoaiMyNeural':
                    raise ConnectionClosedBeforeAudio('closed before audio')
                Path(dest).write_bytes(wav_bytes)

        fake_mod = types.SimpleNamespace(Communicate=FailHoaiMyComm)
        state = {'provider': 'edge', 'voice': 'vi-VN-HoaiMyNeural', 'dead_voices': set(), 'piper': None}
        logs = []
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, {'edge_tts': fake_mod}), \
                patch('pipeline.time.sleep'):
            frames1 = pipeline.synthesize_online_voice(
                'edge', 'vi-VN-HoaiMyNeural', 'Xin chào cả nhà', Path(tmp) / 'seg1.wav',
                log=logs.append, allow_skip=True, edge_state=state,
            )
            self.assertEqual(frames1, 240)
            self.assertEqual(state['voice'], 'en-US-EmmaMultilingualNeural')
            self.assertIn('vi-VN-HoaiMyNeural', state['dead_voices'])
            self.assertEqual(
                called_voices,
                ['vi-VN-HoaiMyNeural', 'vi-VN-HoaiMyNeural', 'en-US-EmmaMultilingualNeural'],
            )

            called_voices.clear()
            frames2 = pipeline.synthesize_online_voice(
                'edge', 'vi-VN-HoaiMyNeural', 'Câu thứ hai', Path(tmp) / 'seg2.wav',
                log=logs.append, allow_skip=True, edge_state=state,
            )
            self.assertEqual(frames2, 240)
            self.assertEqual(called_voices, ['en-US-EmmaMultilingualNeural'])

        self.assertEqual(
            pipeline._edge_fallback_order('vi-VN-NamMinhNeural'),
            [
                'vi-VN-NamMinhNeural',
                'en-US-AndrewMultilingualNeural',
                'en-US-BrianMultilingualNeural',
                'vi-VN-HoaiMyNeural',
            ],
        )

    def test_edge_dub_falls_back_to_piper_offline_when_all_edge_voices_blocked(self):
        import sys
        import types

        wav_bytes = self._sample_wav_bytes()
        edge_calls = []

        class ConnectionClosedBeforeAudio(Exception):
            pass

        class AlwaysBlockedComm:
            def __init__(self, text, voice, rate='+0%', pitch='+0Hz', **kw):
                edge_calls.append((voice, text))

            def save_sync(self, dest):
                raise ConnectionClosedBeforeAudio('blocked by Microsoft')

        fake_mod = types.SimpleNamespace(Communicate=AlwaysBlockedComm)
        fake_piper = object()
        piper_texts = []

        def fake_synth(voice_obj, spk, text, path, speed=1.0):
            self.assertIs(voice_obj, fake_piper)
            piper_texts.append(text)
            Path(path).write_bytes(wav_bytes)
            return 240

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            logs = []
            cfg = Config(
                'src', tmp_path,
                tts_provider='edge', tts_voice='vi-VN-HoaiMyNeural', voice=pipeline.VOICES[0].key,
            )
            with patch('pipeline.tool', side_effect=lambda name: f'/fake/{name}'):
                pipe = pipeline.Pipeline(cfg, logs.append, lambda *_: None, Event())
            pipe.dest = tmp_path
            pipe.work = tmp_path / '_work'
            pipe.work.mkdir()
            rows = [
                pipeline.Segment(0.0, 1.5, '你好', 'Xin chào'),
                pipeline.Segment(1.6, 3.0, '谢谢', 'Cảm ơn nhiều'),
            ]
            dub_wav = tmp_path / 'voice_vi.wav'
            with patch.dict(sys.modules, {'edge_tts': fake_mod}), \
                    patch('pipeline.time.sleep'), \
                    patch.object(pipe.stop, 'wait', return_value=False), \
                    patch('pipeline.load_voice', return_value=fake_piper) as mock_load, \
                    patch('pipeline.synthesize_voice', side_effect=fake_synth):
                pipe.dub(rows, 3.5, dub_wav)

            self.assertTrue(dub_wav.is_file())
            with wave.open(str(dub_wav), 'rb') as wf:
                self.assertGreater(wf.getnframes(), 0)
            mock_load.assert_called_once()
            self.assertEqual(piper_texts, ['Xin chào', 'Cảm ơn nhiều'])
            # Edge should only have been attempted on segment 1; segment 2 goes straight to Piper.
            self.assertTrue(all(txt == 'Xin chào' for _, txt in edge_calls))
            self.assertTrue(any('Piper Offline' in msg for msg in logs))


class VieNeuCloneTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which('ffmpeg'), 'Needs system ffmpeg')
    def test_enroll_custom_voice_real_ffmpeg_mp3_mp4_and_reject_short(self):
        import subprocess
        ffmpeg = shutil.which('ffmpeg')
        with tempfile.TemporaryDirectory() as tmp, patch.object(pipeline, 'DATA', Path(tmp)):
            root = Path(tmp)
            # 1. Stereo MP3 with 0.4s leading silence + 3.5s speech tone
            mp3 = root / 'phone_recording.mp3'
            subprocess.run(
                [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                 '-f', 'lavfi', '-i', 'anullsrc=r=48000:cl=stereo:d=0.4',
                 '-f', 'lavfi', '-i', 'sine=frequency=260:sample_rate=48000:duration=3.5',
                 '-filter_complex', '[0:a][1:a]concat=n=2:v=0:a=1[a]',
                 '-map', '[a]', '-c:a', 'libmp3lame', str(mp3)],
                check=True,
            )
            # 2. MP4 video containing audio (user drops their own video clip!)
            mp4 = root / 'self_intro.mp4'
            subprocess.run(
                [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                 '-f', 'lavfi', '-i', 'color=c=black:s=160x120:d=3',
                 '-f', 'lavfi', '-i', 'sine=frequency=340:duration=3',
                 '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(mp4)],
                check=True,
            )
            # 3. Too-short 0.6s WAV clip
            short = root / 'too_short.wav'
            subprocess.run(
                [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                 '-f', 'lavfi', '-i', 'sine=frequency=300:duration=0.6',
                 '-ac', '1', '-ar', '44100', str(short)],
                check=True,
            )

            with patch('pipeline.tool', return_value=ffmpeg):
                p1 = pipeline.enroll_custom_voice('Giọng của tôi', mp3)
                p2 = pipeline.enroll_custom_voice('Từ video', mp4)
                with self.assertRaisesRegex(ValueError, 'quá ngắn'):
                    pipeline.enroll_custom_voice('Ngắn quá', short)

            # Verify cleaned 44.1 kHz mono WAV format & profile persistence
            self.assertTrue(Path(p1['wav_path']).is_file())
            self.assertGreaterEqual(p1['duration'], 2.5)
            with wave.open(p1['wav_path'], 'rb') as wf:
                self.assertEqual((wf.getnchannels(), wf.getsampwidth(), wf.getframerate()), (1, 2, 44100))

            self.assertTrue(Path(p2['wav_path']).is_file())
            self.assertGreaterEqual(p2['duration'], 2.0)

            choices = pipeline.get_vieneu_voice_choices()
            self.assertEqual(choices[0][0], f"clone:{p2['id']}")
            self.assertEqual(choices[1][0], f"clone:{p1['id']}")
            self.assertEqual(len(pipeline.list_custom_voices()), 2)

            # Delete removes both metadata and WAV file
            self.assertTrue(pipeline.delete_custom_voice(f"clone:{p1['id']}"))
            self.assertFalse(Path(p1['wav_path']).exists())
            self.assertEqual(len(pipeline.list_custom_voices()), 1)

    @unittest.skipUnless(shutil.which('ffmpeg'), 'Needs system ffmpeg')
    def test_load_synthesize_dub_and_preview_vieneu_clone_and_preset(self):
        import subprocess
        import sys
        import types

        ffmpeg = shutil.which('ffmpeg')
        created_engines = []

        class FakeVieneuEngine:
            def __init__(self, mode='v3turbo', **kw):
                self.mode = mode
                self.kw = kw
                self.sample_rate = 24000 if mode == 'v3nano' else 48000
                self.encode_calls = []
                self.infer_calls = []
                self.closed = False
                created_engines.append(self)

            def list_preset_voices(self):
                if self.mode == 'v3nano':
                    return [('Minh Quân', 'Minh Quân'), ('Ái Hân', 'Ái Hân')]
                return [('Hải Đăng', 'Hải Đăng'), ('Mai Anh', 'Mai Anh')]

            def encode_reference(self, ref_audio, denoise=True):
                self.encode_calls.append((ref_audio, denoise))
                return [1.0] * 192, [[0.0] * 16] * 10

            def infer(self, text, voice=None, speed=1.0, apply_watermark=True, **kw):
                self.infer_calls.append((text, voice, speed, apply_watermark))
                return [0.25] * self.sample_rate

            def close(self):
                self.closed = True

        fake_mod = types.SimpleNamespace(Vieneu=lambda mode='v3turbo', **kw: FakeVieneuEngine(mode=mode, **kw))

        with tempfile.TemporaryDirectory() as tmp, patch.object(pipeline, 'DATA', Path(tmp)), \
                patch.dict(sys.modules, {'vieneu': fake_mod}):
            root = Path(tmp)
            ref_wav = root / 'ref.wav'
            subprocess.run(
                [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                 '-f', 'lavfi', '-i', 'sine=frequency=280:duration=3.0',
                 '-ac', '1', '-ar', '44100', str(ref_wav)],
                check=True,
            )
            with patch('pipeline.tool', return_value=ffmpeg):
                prof = pipeline.enroll_custom_voice('Giọng An', ref_wav)
                voice_id = f"clone:{prof['id']}"

                # 1. Pipeline.dub encodes reference ONCE across 2 segments and closes engine in finally
                cfg = Config(
                    'src', root,
                    tts_provider='vieneu', tts_voice=voice_id, vieneu_mode='v3turbo', voice_speed=1.25,
                )
                pipe = pipeline.Pipeline(cfg, lambda *_: None, lambda *_: None, Event())
                pipe.dest = root
                pipe.work = root / '_work'
                pipe.work.mkdir()
                rows = [
                    pipeline.Segment(0.0, 1.5, '你好', 'Xin chào mọi người'),
                    pipeline.Segment(1.6, 3.0, '谢谢', 'Cảm ơn đã xem video'),
                ]
                out_wav = root / 'dub_cloned.wav'
                pipe.dub(rows, 3.5, out_wav)
                self.assertTrue(out_wav.is_file() and out_wav.stat().st_size > 1000)

                eng = created_engines[0]
                self.assertEqual(eng.mode, 'v3turbo')
                self.assertEqual(eng.kw.get('backend'), 'onnx')
                self.assertEqual(eng.kw.get('precision'), 'fp32')
                self.assertEqual(len(eng.encode_calls), 1)
                self.assertEqual(len(eng.infer_calls), 2)
                self.assertTrue(all(isinstance(v, dict) and 'speaker_emb' in v and not wm for _, v, _, wm in eng.infer_calls))
                self.assertTrue(eng.closed)

                # 2. v3nano maps Turbo-only preset 'preset:Hải Đăng' -> 'Minh Quân' cleanly & passes speed natively
                fake_winsound = types.SimpleNamespace(SND_FILENAME=1, SND_NODEFAULT=2, PlaySound=lambda *a: None)
                with patch.dict(sys.modules, {'winsound': fake_winsound}):
                    pipeline.preview_voice(
                        pipeline.DEFAULT_VOICE, 0, root, lambda *_: None,
                        speed=1.15, tts_provider='vieneu', tts_voice='preset:Hải Đăng', vieneu_mode='v3nano',
                    )
                nano_eng = created_engines[1]
                self.assertEqual(nano_eng.mode, 'v3nano')
                self.assertEqual(nano_eng.infer_calls[0][1], 'Minh Quân')
                self.assertAlmostEqual(nano_eng.infer_calls[0][2], 1.15, places=2)
                self.assertTrue(nano_eng.closed)


if __name__ == '__main__':
    unittest.main()
