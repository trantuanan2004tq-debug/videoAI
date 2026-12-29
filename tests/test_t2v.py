import base64
import json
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

import pipeline
import t2v


class PromptAndProjectTests(unittest.TestCase):
    def test_parse_and_export_prompt_txt_roundtrip(self):
        chars, scenes = t2v.parse_prompt_txt(t2v.SAMPLE_PROMPT_TEMPLATE, default_duration=8)
        self.assertIn('golden retriever puppy', chars)
        self.assertEqual(len(scenes), 3)
        self.assertEqual(scenes[0].title, 'SCENE 1: Nắng sớm bên cửa sổ')
        self.assertIn('sunlit window', scenes[0].prompt)
        self.assertIn('chú cún nhỏ', scenes[0].narration)
        self.assertEqual(scenes[0].duration, 8)

        exported = t2v.export_prompt_txt(chars, scenes)
        chars2, scenes2 = t2v.parse_prompt_txt(exported, default_duration=8)
        self.assertEqual(chars2, chars)
        self.assertEqual([s.title for s in scenes2], [s.title for s in scenes])
        self.assertEqual([s.prompt for s in scenes2], [s.prompt for s in scenes])
        self.assertEqual([s.narration for s in scenes2], [s.narration for s in scenes])

    def test_parse_vietnamese_headers_and_plain_fallback(self):
        vn_txt = (
            'CẢNH 1: Mở đầu\n'
            'Wide shot of misty bamboo forest.\n'
            'LỜI DẪN: Câu chuyện bắt đầu từ khu rừng trúc.\n\n'
            'CẢNH 2: Cao trào\n'
            'Close-up hero drawing glowing sword.\n'
        )
        chars, scenes = t2v.parse_prompt_txt(vn_txt)
        self.assertEqual(chars, '')
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0].title, 'SCENE 1: Mở đầu')
        self.assertEqual(scenes[0].narration, 'Câu chuyện bắt đầu từ khu rừng trúc.')

        plain = 'A futuristic city at sunset.\n\nA drone flying through neon rain.\n'
        _, p_scenes = t2v.parse_prompt_txt(plain)
        self.assertEqual(len(p_scenes), 2)
        self.assertEqual(p_scenes[0].title, 'SCENE 1')
        self.assertIn('futuristic city', p_scenes[0].prompt)

    def test_compose_scene_prompt_merges_prefix_characters_and_prompt(self):
        card = t2v.SceneCard(title='SCENE 1', prompt='Hero leaps across rooftops.')
        out = t2v.compose_scene_prompt(card, characters='Young warrior in blue silk', prefix='4K cinematic, 24fps')
        self.assertIn('4K cinematic, 24fps', out)
        self.assertIn('Young warrior in blue silk', out)
        self.assertIn('Hero leaps across rooftops.', out)

    def test_project_and_settings_persistence_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(pipeline, 'DATA', Path(tmp)):
            t2v.save_t2v_settings({
                'provider': 'fal',
                'aspect_ratio': '9:16',
                'duration': 8,
                'resolution': '1080p',
                'visual_style': 'anime3d',
                'scene_count': '6',
                'prefix': 'Pixar style',
                'auto_merge': False,
                'add_narration': True,
                'output': tmp,
                'providers': {'fal': {'model': 'kling/v4/text-to-video', 'api_key': 'fal-key-123'}},
            })
            loaded = t2v.load_t2v_settings()
            self.assertEqual(loaded['provider'], 'fal')
            self.assertEqual(loaded['aspect_ratio'], '9:16')
            self.assertEqual(loaded['duration'], 8)
            self.assertEqual(loaded['resolution'], '1080p')
            self.assertEqual(loaded['visual_style'], 'anime3d')
            self.assertEqual(loaded['providers']['fal']['api_key'], 'fal-key-123')
            self.assertFalse(loaded['auto_merge'])
            self.assertTrue(loaded['add_narration'])

            # Invalid settings fall back safely
            (Path(tmp) / 't2v_settings.json').write_text(json.dumps({
                'provider': 'bad', 'aspect_ratio': '4:3', 'duration': 99, 'resolution': '8k',
            }), encoding='utf-8')
            safe = t2v.load_t2v_settings()
            self.assertEqual((safe['provider'], safe['aspect_ratio'], safe['duration'], safe['resolution']),
                             ('gemini_omni', '16:9', 8, '720p'))

            proj = t2v.StoryboardProject(
                characters='Cyberpunk cat',
                prefix='Neon lighting',
                aspect_ratio='9:16',
                duration=8,
                provider='pollinations',
                scenes=[t2v.SceneCard(title='SCENE 1', prompt='Cat on neon roof', narration='Chú mèo trên mái nhà')],
            )
            proj_file = Path(tmp) / 'demo.dora.json'
            t2v.save_t2v_project(proj_file, proj)
            restored = t2v.load_t2v_project(proj_file)
            self.assertEqual(restored.characters, 'Cyberpunk cat')
            self.assertEqual(restored.aspect_ratio, '9:16')
            self.assertEqual(len(restored.scenes), 1)
            self.assertEqual(restored.scenes[0].narration, 'Chú mèo trên mái nhà')


class ScriptAndStoryboardTests(unittest.TestCase):
    def test_parse_subtitle_file_deduplicates_rolling_youtube_vtt(self):
        vtt = (
            'WEBVTT\nKind: captions\nLanguage: vi\n\n'
            '00:00:00.000 --> 00:00:02.000 align:start position:0%\n'
            'Xin chào <00:00:00.500><c>các bạn</c>\n\n'
            '00:00:02.000 --> 00:00:04.000\n'
            'Xin chào các bạn hôm nay chúng ta\n\n'
            '00:00:04.000 --> 00:00:06.000\n'
            'Xin chào các bạn hôm nay chúng ta\n'
            'sẽ khám phá câu chuyện kỳ thú.\n'
        )
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'sub.vi.vtt'
            p.write_text(vtt, encoding='utf-8')
            clean = t2v._parse_subtitle_file(p)
        self.assertEqual(clean.splitlines(), [
            'Xin chào các bạn',
            'hôm nay chúng ta',
            'sẽ khám phá câu chuyện kỳ thú.',
        ])

    def test_extract_script_from_youtube_uses_fast_subtitle_path(self):
        def fake_run(args, *, env, stop, timeout=300):
            out_idx = args.index('-o') + 1
            work = Path(args[out_idx]).parent
            (work / 'src.info.json').write_text(json.dumps({'title': 'Phim hoạt hình mẫu'}), encoding='utf-8')
            (work / 'src.vi.vtt').write_text(
                'WEBVTT\n\n00:00:00.000 --> 00:00:03.000\nMột chú cáo nhỏ bước vào khu rừng đầy ánh sáng.\n',
                encoding='utf-8',
            )
            return 0, 'ok'

        with patch('t2v.tool', return_value='/usr/bin/ffmpeg'), \
                patch('t2v.optional_tool', return_value=None), \
                patch('t2v._run_subprocess_checked', side_effect=fake_run) as run_mock:
            title, script = t2v.extract_script_from_source('https://www.youtube.com/watch?v=dQw4w9WgXcQ')
        self.assertEqual(title, 'Phim hoạt hình mẫu')
        self.assertIn('chú cáo nhỏ', script)
        # Should finish in 1 yt-dlp call without downloading audio or calling FFmpeg
        run_mock.assert_called_once()

    def test_extract_script_falls_back_to_whisper_when_no_captions(self):
        def fake_run(args, *, env, stop, timeout=300):
            if '--skip-download' in args:
                work = Path(args[args.index('-o') + 1]).parent
                (work / 'src.info.json').write_text(json.dumps({'title': 'No Sub Video'}), encoding='utf-8')
                return 0, 'no subs'
            if '-f' in args and 'ba/b' in args:
                work = Path(args[args.index('-o') + 1]).parent
                (work / 'audio.m4a').write_bytes(b'audio')
                return 0, 'downloaded'
            # ffmpeg extraction to speech.wav
            Path(args[-1]).write_bytes(b'RIFF0000WAVE')
            return 0, 'wav'

        fake_fw = ModuleType('faster_whisper')
        fake_model = Mock()
        fake_model.transcribe.return_value = (
            [SimpleNamespace(text='Đoạn thoại thứ nhất.'), SimpleNamespace(text='Đoạn thoại thứ hai.')],
            SimpleNamespace(language='vi'),
        )
        fake_fw.WhisperModel = Mock(return_value=fake_model)

        with patch('t2v.tool', return_value='/usr/bin/ffmpeg'), \
                patch('t2v.optional_tool', return_value=None), \
                patch('t2v._run_subprocess_checked', side_effect=fake_run), \
                patch('t2v._whisper_model_dir', return_value=Path('/tmp/model')), \
                patch('t2v._ct2_model_path', return_value='/tmp/model'), \
                patch.dict(sys.modules, {'faster_whisper': fake_fw}):
            title, script = t2v.extract_script_from_source('https://www.youtube.com/watch?v=abc12345678')
        self.assertEqual(title, 'No Sub Video')
        self.assertEqual(script, 'Đoạn thoại thứ nhất.\nĐoạn thoại thứ hai.')

    def test_generate_storyboard_from_script_parses_llm_json(self):
        fake_json = json.dumps({
            'characters_description': 'A silver-haired swordsman in dark indigo robes.',
            'scenes': [
                {
                    'title': 'Mở đầu trên đỉnh núi',
                    'prompt': 'Sweeping aerial shot over misty peaks where the swordsman stands.',
                    'narration': 'Trên đỉnh núi mây phủ, kiếm khách lặng lẽ nhìn về phương đông.',
                    'duration': 6,
                },
                {
                    'title': 'SCENE 2: Xuất kiếm',
                    'prompt': 'Dynamic close-up of his sword glowing with cyan aura.',
                    'narration': 'Ánh kiếm lóe sáng xé toạc màn sương.',
                    'duration': 8,
                },
            ],
        }, ensure_ascii=False)
        with patch('t2v._call_gemini', return_value=(fake_json, 'gemini-2.5-flash')):
            chars, scenes = t2v.generate_storyboard_from_script(
                'Kịch bản gốc về kiếm khách trên núi.',
                title='Kiếm Hiệp',
                scene_count='2',
                visual_style='anime3d',
                llm_provider='gemini',
                llm_api_key='test-key',
            )
        self.assertIn('silver-haired swordsman', chars)
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0].title, 'SCENE 1: Mở đầu trên đỉnh núi')
        self.assertEqual(scenes[1].duration, 8)

        with self.assertRaisesRegex(RuntimeError, 'bộ dịch AI'):
            t2v.generate_storyboard_from_script('test', llm_provider='marian')


class ProviderGenerationTests(unittest.TestCase):
    def test_gemini_omni_polls_interaction_and_files_then_downloads(self):
        card = t2v.SceneCard(title='SCENE 1', prompt='A dragon soaring above neon clouds.')
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'scene_01.mp4'
            with patch('t2v._http_post_json', return_value={'id': 'inter-1', 'status': 'in_progress'}) as post_m, \
                    patch('t2v._http_get_json', side_effect=[
                        {'id': 'inter-1', 'status': 'completed', 'steps': [{'content': [{'type': 'video', 'uri': 'https://generativelanguage.googleapis.com/v1beta/files/vid123'}]}]},
                        {'state': 'ACTIVE'},
                    ]), \
                    patch('t2v._download_binary', side_effect=lambda url, p, **kw: (p.write_bytes(b'mp4data'), p)[1]) as dl_m, \
                    patch.object(Event, 'wait', return_value=False):
                out = t2v.generate_scene_video(
                    card, dest, provider='gemini_omni', api_key='gkey',
                    aspect_ratio='9:16', duration=6, resolution='720p',
                )
            self.assertEqual(out, dest)
            self.assertEqual(dest.read_bytes(), b'mp4data')
            payload = post_m.call_args.args[1]
            self.assertEqual(payload['model'], 'gemini-omni-1.2-flash')
            self.assertEqual(payload['response_format']['aspect_ratio'], '9:16')
            self.assertEqual(payload['response_format']['duration'], '6s')
            self.assertIn('alt=media', dl_m.call_args.args[0])

    def test_gemini_omni_inline_bytes_and_billing_hint(self):
        card = t2v.SceneCard(title='SCENE 1', prompt='Ocean wave')
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'inline.mp4'
            b64 = base64.b64encode(b'fake-mp4-bytes').decode('ascii')
            with patch('t2v._http_post_json', return_value={'outputs': [{'mime_type': 'video/mp4', 'data': b64}]}):
                t2v.generate_scene_video(card, dest, provider='gemini_omni', api_key='gkey')
            self.assertEqual(dest.read_bytes(), b'fake-mp4-bytes')

            with patch('t2v._http_post_json', side_effect=RuntimeError('HTTP 403 billing required')):
                with self.assertRaisesRegex(RuntimeError, 'Pollinations'):
                    t2v.generate_scene_video(card, dest, provider='gemini_omni', api_key='gkey')

    def test_fal_queue_polls_and_downloads_video(self):
        card = t2v.SceneCard(title='SCENE 1', prompt='Cyberpunk alley in rain')
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp) / 'fal.mp4'
            with patch('t2v._http_post_json', return_value={
                'status_url': 'https://queue.fal.run/status/1',
                'response_url': 'https://queue.fal.run/response/1',
            }), patch('t2v._http_get_json', side_effect=[
                {'status': 'IN_PROGRESS'},
                {'status': 'COMPLETED'},
                {'video': {'url': 'https://fal.media/files/out.mp4'}},
            ]), patch('t2v._download_binary', side_effect=lambda url, p, **kw: (p.write_bytes(b'falmp4'), p)[1]), \
                    patch.object(Event, 'wait', return_value=False):
                out = t2v.generate_scene_video(card, dest, provider='fal', api_key='fal-secret', duration=5)
            self.assertEqual(out.read_bytes(), b'falmp4')

    def test_nano_banana_and_pollinations_animate_image_and_overlay_narration(self):
        card = t2v.SceneCard(title='SCENE 1', prompt='Cozy cafe', narration='Một quán cà phê ấm cúng.')
        with tempfile.TemporaryDirectory() as tmp:
            dest1 = Path(tmp) / 'nb.mp4'
            img_b64 = base64.b64encode(b'\x89PNG' + b'0' * 2048).decode('ascii')
            with patch('t2v._http_post_json', return_value={'outputs': [{'type': 'image', 'data': img_b64}]}), \
                    patch('t2v._animate_image_to_mp4', side_effect=lambda img, dst, **kw: (dst.write_bytes(b'vid1'), dst)[1]) as anim_m, \
                    patch('t2v._overlay_narration_on_clip', side_effect=lambda p, *a, **kw: p) as narr_m:
                t2v.generate_scene_video(
                    card, dest1, provider='gemini_storyboard', api_key='gkey',
                    add_narration=True, tts_opts={'tts_provider': 'piper'},
                )
            anim_m.assert_called_once()
            narr_m.assert_called_once()

            dest2 = Path(tmp) / 'pol.mp4'
            with patch('t2v._download_binary', side_effect=lambda url, p, **kw: (p.write_bytes(b'\xff\xd8' + b'1' * 2048), p)[1]), \
                    patch('t2v._animate_image_to_mp4', side_effect=lambda img, dst, **kw: (dst.write_bytes(b'vid2'), dst)[1]) as anim2:
                t2v.generate_scene_video(card, dest2, provider='pollinations', api_key='', motion_index=2)
            anim2.assert_called_once()


@unittest.skipUnless(shutil.which('ffmpeg') and shutil.which('ffprobe'), 'Needs system ffmpeg/ffprobe')
class RealFfmpegT2vSmokeTests(unittest.TestCase):
    def test_animate_image_overlay_audioless_and_merge_mixed_clips(self):
        ffmpeg = shutil.which('ffmpeg')
        ffprobe = shutil.which('ffprobe')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # 1. Create a real test image with ffmpeg
            img = root / 'frame.png'
            subprocess.run(
                [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                 '-f', 'lavfi', '-i', 'color=c=navy:s=640x360', '-frames:v', '1', str(img)],
                check=True,
            )
            clip_with_audio = root / 'scene_01.mp4'
            with patch('t2v.tool', side_effect=lambda name: ffmpeg if name == 'ffmpeg' else ffprobe):
                t2v._animate_image_to_mp4(
                    img, clip_with_audio, aspect_ratio='16:9', resolution='720p',
                    duration=3, motion_index=0, hw_encode=False,
                )
            self.assertTrue(clip_with_audio.is_file() and clip_with_audio.stat().st_size > 1000)

            # 2. Create a second clip with NO audio stream (like silent fal.ai / Kling outputs)
            clip_silent = root / 'scene_02.mp4'
            subprocess.run(
                [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                 '-f', 'lavfi', '-i', 'color=c=darkred:s=640x360:d=3', '-an',
                 '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(clip_silent)],
                check=True,
            )

            # 3. Overlay a synthesized WAV onto the audio-less clip cleanly
            def fake_synth(voice_obj, spk, text, wav_path, speed=1.0):
                with wave.open(str(wav_path), 'wb') as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(16000)
                    wf.writeframes(b'\x00\x00' * 16000)
                return 16000

            with patch('t2v.tool', side_effect=lambda name: ffmpeg if name == 'ffmpeg' else ffprobe), \
                    patch('t2v.load_voice', return_value=Mock()), \
                    patch('t2v.synthesize_voice', side_effect=fake_synth):
                t2v._overlay_narration_on_clip(
                    clip_silent, 'Lời dẫn kiểm thử',
                    tts_opts={'tts_provider': 'piper', 'voice': 'vi_VN-vais1000-medium', 'speaker_id': 0, 'voice_speed': 1.0},
                    stop=Event(),
                )

            # 4. Also create a 3rd strictly audio-less clip and merge all 3 clips seamlessly!
            clip_no_audio_3 = root / 'scene_03.mp4'
            subprocess.run(
                [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                 '-f', 'lavfi', '-i', 'color=c=darkgreen:s=360x640:d=3', '-an',
                 '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(clip_no_audio_3)],
                check=True,
            )
            merged = root / 'final_merged.mp4'
            with patch('t2v.tool', side_effect=lambda name: ffmpeg if name == 'ffmpeg' else ffprobe):
                t2v.merge_scene_videos(
                    [clip_with_audio, clip_silent, clip_no_audio_3],
                    merged, aspect_ratio='16:9', resolution='720p', hw_encode=False,
                )
            self.assertTrue(merged.is_file() and merged.stat().st_size > 2000)
            probe = subprocess.run(
                [ffprobe, '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(merged)],
                capture_output=True, text=True, check=True,
            )
            info = json.loads(probe.stdout)
            codecs = {s['codec_type'] for s in info['streams']}
            self.assertEqual(codecs, {'video', 'audio'})
            self.assertGreaterEqual(float(info['format']['duration']), 7.5)

    def test_merge_storyboard_video_non_destructive_autofit_ducking_and_subtitles(self):
        import hashlib
        ffmpeg = shutil.which('ffmpeg')
        ffprobe = shutil.which('ffprobe')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Clip 1: 3s WITH 440Hz native audio (like muse.ai / Google Flow output)
            clip1 = root / 'muse_scene_1.mp4'
            subprocess.run(
                [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                 '-f', 'lavfi', '-i', 'color=c=navy:s=640x360:d=3',
                 '-f', 'lavfi', '-i', 'sine=frequency=440:duration=3',
                 '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', '-ar', '44100', '-ac', '2',
                 str(clip1)],
                check=True,
            )
            # Clip 2: 3s SILENT video (no audio stream, like Kling/PixVerse silent output)
            clip2 = root / 'flow_scene_2.mp4'
            subprocess.run(
                [ffmpeg, '-hide_banner', '-loglevel', 'error', '-y',
                 '-f', 'lavfi', '-i', 'color=c=darkgreen:s=360x640:d=3', '-an',
                 '-c:v', 'libx264', '-pix_fmt', 'yuv420p', str(clip2)],
                check=True,
            )

            # Record original hashes & mtimes to guarantee non-destructive behavior
            hash1_before = hashlib.sha256(clip1.read_bytes()).hexdigest()
            hash2_before = hashlib.sha256(clip2.read_bytes()).hexdigest()
            mtime1_before = clip1.stat().st_mtime_ns
            mtime2_before = clip2.stat().st_mtime_ns

            # Synthesize 5.2s WAV for Scene 1 (longer than 3s clip -> triggers tpad!) and 1.8s WAV for Scene 2
            synth_calls = []
            def fake_synth(voice_obj, spk, text, wav_path, speed=1.0):
                synth_calls.append(text)
                dur_sec = 5.2 if len(synth_calls) == 1 else 1.8
                sr = 16000
                nframes = int(sr * dur_sec)
                with wave.open(str(wav_path), 'wb') as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(sr)
                    wf.writeframes(b'\x10\x00' * nframes)
                return nframes

            scenes = [
                t2v.SceneCard(
                    title='SCENE 1: Rừng thần tiên',
                    prompt='Magical glowing forest',
                    narration='Chào mừng bạn đến với khu rừng thần tiên, nơi mọi giấc mơ kỳ diệu đều trở thành hiện thực hôm nay!',
                    video_path=str(clip1),
                ),
                t2v.SceneCard(
                    title='SCENE 2: Bình minh',
                    prompt='Sunrise over peaks',
                    narration='Ánh bình minh dần ló rạng phía chân trời.',
                    video_path=str(clip2),
                ),
            ]
            out_dir = root / 'Thư mục xuất có dấu'
            merged = out_dir / 'final_merged.mp4'
            logs = []
            with patch('t2v.tool', side_effect=lambda name: ffmpeg if name == 'ffmpeg' else ffprobe), \
                    patch('t2v.load_voice', return_value=Mock()) as load_mock, \
                    patch('t2v.synthesize_voice', side_effect=fake_synth):
                res = t2v.merge_storyboard_video(
                    scenes, merged,
                    aspect_ratio='16:9', resolution='720p', hw_encode=False,
                    add_narration=True, burn_subtitles=True, orig_audio_vol=0.25,
                    tts_opts={'tts_provider': 'piper', 'voice': 'vi_VN-vais1000-medium', 'speaker_id': 0, 'voice_speed': 1.0},
                    log=logs.append,
                )

            # 1. Non-destructive guarantee: source clips untouched byte-for-byte
            self.assertEqual(hashlib.sha256(clip1.read_bytes()).hexdigest(), hash1_before)
            self.assertEqual(hashlib.sha256(clip2.read_bytes()).hexdigest(), hash2_before)
            self.assertEqual(clip1.stat().st_mtime_ns, mtime1_before)
            self.assertEqual(clip2.stat().st_mtime_ns, mtime2_before)
            # Piper model loaded only once across both scenes
            load_mock.assert_called_once()

            # 2. Output MP4 valid, stereo audio, duration >= 7.5s (Scene 1 extended via tpad ~4.87s + Scene 2 3.0s)
            self.assertTrue(res['video'].is_file() and res['video'].stat().st_size > 2000)
            self.assertEqual(res['scene_count'], 2)
            self.assertGreaterEqual(res['duration'], 7.5)
            self.assertTrue(any('tự kéo êm khung cuối' in m for m in logs))
            probe = subprocess.run(
                [ffprobe, '-v', 'error', '-show_format', '-show_streams', '-of', 'json', str(merged)],
                capture_output=True, text=True, check=True,
            )
            info = json.loads(probe.stdout)
            codecs = {s['codec_type'] for s in info['streams']}
            self.assertEqual(codecs, {'video', 'audio'})
            self.assertGreaterEqual(float(info['format']['duration']), 7.5)

            # 3. Global SRT written with Vietnamese diacritics from both scenes
            srt_file = res['srt']
            self.assertIsNotNone(srt_file)
            self.assertTrue(srt_file.is_file())
            srt_text = srt_file.read_text(encoding='utf-8-sig')
            self.assertIn('khu rừng thần tiên', srt_text)
            self.assertIn('Ánh bình minh', srt_text)

            # 4. Single-scene export works cleanly & corrupt clip gives clear scene-level error
            single_out = out_dir / 'single.mp4'
            with patch('t2v.tool', side_effect=lambda name: ffmpeg if name == 'ffmpeg' else ffprobe):
                s_res = t2v.merge_storyboard_video(
                    [scenes[1]], single_out,
                    aspect_ratio='9:16', resolution='720p', hw_encode=False,
                    add_narration=False, burn_subtitles=True, orig_audio_vol=0.0,
                )
            self.assertTrue(s_res['video'].is_file())
            self.assertEqual(s_res['scene_count'], 1)

            corrupt = root / 'broken.mp4'
            corrupt.write_bytes(b'not a real video file')
            with patch('t2v.tool', side_effect=lambda name: ffmpeg if name == 'ffmpeg' else ffprobe):
                with self.assertRaisesRegex(RuntimeError, r'Cảnh #1:'):
                    t2v.merge_storyboard_video(
                        [t2v.SceneCard(title='SCENE 1', video_path=str(corrupt))],
                        out_dir / 'fail.mp4', add_narration=False, burn_subtitles=False,
                    )


class MuseBridgeAndEdgeCaseTests(unittest.TestCase):
    def test_clean_prompt_copy_and_export_never_leak_voice_lines(self):
        chars = 'Young explorer in a red jacket, warm Pixar 3D look.'
        scenes = [
            t2v.SceneCard(
                title='SCENE 1: Bước vào hang động',
                prompt='Wide tracking shot of the explorer entering a glowing crystal cave.',
                narration='Cậu bé bước vào hang động pha lê đầy bí ẩn.',
            ),
            t2v.SceneCard(
                title='SCENE 2: Phát hiện viên ngọc',
                prompt='Close-up of the glowing blue crystal reflecting in his eyes.',
                narration='Trước mắt cậu là một viên ngọc tỏa sáng rực rỡ.',
            ),
        ]
        single = t2v.format_scene_prompt_for_web(scenes[0], characters=chars, prefix='4K ultra detailed')
        self.assertIn('4K ultra detailed', single)
        self.assertIn('red jacket', single)
        self.assertIn('crystal cave', single)
        self.assertNotIn('VOICE:', single)
        self.assertNotIn('Cậu bé', single)

        exported = t2v.export_clean_prompts_txt(chars, scenes, prefix='4K ultra detailed')
        self.assertIn('[CHARACTERS Description]', exported)
        self.assertIn('SCENE 1: Bước vào hang động', exported)
        self.assertIn('SCENE 2: Phát hiện viên ngọc', exported)
        self.assertIn('crystal cave', exported)
        self.assertIn('blue crystal', exported)
        self.assertNotIn('VOICE:', exported)
        self.assertNotIn('Cậu bé', exported)
        self.assertNotIn('tỏa sáng rực rỡ', exported)

    def test_match_clips_to_scenes_explicit_browser_duplicates_and_mtime_order(self):
        import os
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Mode 1: Explicit numbers out-of-order + Vietnamese label + ignore final_merged & 0-byte & .txt
            d1 = root / 'explicit'
            d1.mkdir()
            for name, content in (
                ('scene_10.mp4', b'10'),
                ('scene_2.mp4', b'2'),
                ('cảnh 1.mp4', b'1'),
                ('03_climax.mp4', b'3'),
                ('final_merged.mp4', b'ignore-me'),
                ('broken_empty.mp4', b''),
                ('readme.txt', b'text'),
            ):
                (d1 / name).write_bytes(content)
            # Sparse exact-slot matching: scene_10 lands directly on index 9 of a 10-scene board
            assigned, extra, ordered = t2v.match_clips_to_scenes(d1, scene_count=10)
            self.assertEqual([p.name for p in ordered], ['cảnh 1.mp4', 'scene_2.mp4', '03_climax.mp4', 'scene_10.mp4'])
            self.assertEqual(
                {k: v.name for k, v in assigned.items()},
                {0: 'cảnh 1.mp4', 1: 'scene_2.mp4', 2: '03_climax.mp4', 9: 'scene_10.mp4'},
            )
            self.assertEqual(extra, [])

            # Mode 2: Windows browser duplicate download pattern: clip.mp4, clip (1).mp4, clip (2).mp4, clip (10).mp4
            d2 = root / 'dups'
            d2.mkdir()
            dup_names = ['muse_video (10).mp4', 'muse_video (2).mp4', 'muse_video.mp4', 'muse_video (1).mp4']
            for idx, name in enumerate(dup_names):
                p = d2 / name
                p.write_bytes(b'data')
                # Scramble mtimes intentionally to prove duplicate-number ordering wins
                os.utime(p, (100000 - idx * 100, 100000 - idx * 100))
            _, _, ordered2 = t2v.match_clips_to_scenes(d2, scene_count=4)
            self.assertEqual(
                [p.name for p in ordered2],
                ['muse_video.mp4', 'muse_video (1).mp4', 'muse_video (2).mp4', 'muse_video (10).mp4'],
            )

            # Mode 3: Random web UUID downloads sorted ascending by mtime, with extra clips returned cleanly
            d3 = root / 'uuids'
            d3.mkdir()
            u_files = []
            for name, ts in (('z9x8_abc.mp4', 1700000100), ('a1b2_def.mp4', 1700000200), ('m5n6_ghi.mp4', 1700000300)):
                p = d3 / name
                p.write_bytes(b'vid')
                os.utime(p, (ts, ts))
                u_files.append(p)
            assigned3, extra3, ordered3 = t2v.match_clips_to_scenes(list(reversed(u_files)), scene_count=2)
            self.assertEqual([p.name for p in ordered3], ['z9x8_abc.mp4', 'a1b2_def.mp4', 'm5n6_ghi.mp4'])
            self.assertEqual([assigned3[0].name, assigned3[1].name], ['z9x8_abc.mp4', 'a1b2_def.mp4'])
            self.assertEqual([p.name for p in extra3], ['m5n6_ghi.mp4'])

    def test_split_narration_for_subtitles_preserves_words_and_monotonic_timing(self):
        long_vi = (
            'Giữa thung lũng đầy sương mù, một cậu bé nhỏ tuổi cầm trên tay chiếc đèn lồng cổ, '
            'lặng lẽ bước qua cây cầu gỗ cũ kỹ để tìm lại kho báu bị lãng quên từ hàng trăm năm trước.'
        )
        cues = t2v._split_narration_for_subtitles(long_vi, 0.1, 9.5, max_chars=40)
        self.assertGreaterEqual(len(cues), 3)
        reconstructed = ' '.join(c.vi for c in cues).split()
        self.assertEqual(reconstructed, long_vi.split())
        prev_end = 0.0
        for cue in cues:
            self.assertGreaterEqual(cue.start, prev_end)
            self.assertGreater(cue.end, cue.start)
            self.assertLessEqual(cue.end, 9.51)
            prev_end = cue.end

    def test_synthesize_narration_wav_caches_piper_and_fails_over_from_edge(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            def fake_synth(voice_obj, spk, text, wav_path, speed=1.0):
                with wave.open(str(wav_path), 'wb') as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(16000)
                    wf.writeframes(b'\x00\x00' * 16000)
                return 16000

            cache = {}
            logs = []
            stop_ev = Event()
            with patch('t2v.load_voice', return_value=Mock()) as load_m, \
                    patch('t2v.synthesize_voice', side_effect=fake_synth):
                d1 = t2v._synthesize_narration_wav(
                    'Câu một', root / 'a.wav',
                    tts_opts={'tts_provider': 'piper', 'voice': 'vi_VN-vais1000-medium', 'speaker_id': 0},
                    stop=stop_ev, piper_cache=cache, edge_state={}, log=logs.append,
                )
                d2 = t2v._synthesize_narration_wav(
                    'Câu hai', root / 'b.wav',
                    tts_opts={'tts_provider': 'piper', 'voice': 'vi_VN-vais1000-medium', 'speaker_id': 0},
                    stop=stop_ev, piper_cache=cache, edge_state={}, log=logs.append,
                )
                self.assertAlmostEqual(d1, 1.0, places=2)
                self.assertAlmostEqual(d2, 1.0, places=2)
                load_m.assert_called_once()

                # Edge failure triggers automatic Piper Offline failover using cached voice
                with patch('t2v.synthesize_online_voice', side_effect=RuntimeError('Edge 503')):
                    d3 = t2v._synthesize_narration_wav(
                        'Câu ba', root / 'c.wav',
                        tts_opts={'tts_provider': 'edge', 'tts_voice': 'vi-VN-HoaiMyNeural', 'voice': 'vi_VN-vais1000-medium', 'speaker_id': 0},
                        stop=stop_ev, piper_cache=cache, edge_state={}, log=logs.append,
                    )
                self.assertAlmostEqual(d3, 1.0, places=2)
                self.assertTrue(any('Piper Offline' in m for m in logs))
                load_m.assert_called_once()

    def test_synthesize_narration_wav_caches_vieneu_across_scenes(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_handle = {'tts': Mock(), 'mode': 'v3turbo', 'voice': {'speaker_emb': [0.1], 'codes': [1]}, 'label': 'MyVoice', 'is_clone': True}
            def fake_synth(handle, text, wav_path, speed=1.0):
                self.assertIs(handle, fake_handle)
                with wave.open(str(wav_path), 'wb') as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)
                    wf.setframerate(24000)
                    wf.writeframes(b'\x00\x00' * 24000)
                return 24000

            v_cache = {}
            with patch('t2v.load_vieneu_voice', return_value=fake_handle) as load_v, \
                    patch('t2v.synthesize_vieneu_voice', side_effect=fake_synth):
                d1 = t2v._synthesize_narration_wav(
                    'Cảnh một', root / 'v1.wav',
                    tts_opts={'tts_provider': 'vieneu', 'tts_voice': 'clone:abc', 'vieneu_mode': 'v3turbo', 'voice_speed': 1.0},
                    stop=Event(), log=None, piper_cache={}, edge_state={}, vieneu_cache=v_cache,
                )
                d2 = t2v._synthesize_narration_wav(
                    'Cảnh hai', root / 'v2.wav',
                    tts_opts={'tts_provider': 'vieneu', 'tts_voice': 'clone:abc', 'vieneu_mode': 'v3turbo', 'voice_speed': 1.0},
                    stop=Event(), log=None, piper_cache={}, edge_state={}, vieneu_cache=v_cache,
                )
            self.assertAlmostEqual(d1, 1.0, places=2)
            self.assertAlmostEqual(d2, 1.0, places=2)
            # Cloned voice model & speaker embedding loaded ONCE across all scenes!
            load_v.assert_called_once_with('clone:abc', mode='v3turbo', stage=unittest.mock.ANY)

    def test_burn_subtitles_and_orig_audio_vol_persistence_and_clamping(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(pipeline, 'DATA', Path(tmp)):
            t2v.save_t2v_settings({
                'duration': 30,
                'burn_subtitles': False,
                'orig_audio_vol': 0.4,
            })
            loaded = t2v.load_t2v_settings()
            self.assertEqual(loaded['duration'], 30)
            self.assertFalse(loaded['burn_subtitles'])
            self.assertAlmostEqual(loaded['orig_audio_vol'], 0.4, places=2)

            # Out-of-range values clamp cleanly
            (Path(tmp) / 't2v_settings.json').write_text(json.dumps({'orig_audio_vol': 5.0}), encoding='utf-8')
            clamped = t2v.load_t2v_settings()
            self.assertEqual(clamped['orig_audio_vol'], 1.0)

            proj = t2v.StoryboardProject(
                burn_subtitles=False, orig_audio_vol=0.15, duration=15,
                scenes=[t2v.SceneCard(title='SCENE 1', duration=15)],
            )
            pf = Path(tmp) / 'p.dora.json'
            t2v.save_t2v_project(pf, proj)
            restored = t2v.load_t2v_project(pf)
            self.assertFalse(restored.burn_subtitles)
            self.assertAlmostEqual(restored.orig_audio_vol, 0.15, places=2)
            self.assertEqual(restored.duration, 15)


class YouTubeDirectFallbackTests(unittest.TestCase):
    def test_format_ytdlp_error_translates_bot_check_403_and_unavailable(self):
        bot_raw = (
            'yt-dlp lỗi (mã 1): ERROR: [youtube] cyH8bLnCuho: '
            "Sign in to confirm you're not a bot. Use --cookies-from-browser or --cookies"
        )
        msg_no_ck = pipeline.format_ytdlp_error(bot_raw, has_cookies=False)
        self.assertIn('YouTube đang yêu cầu xác minh', msg_no_ck)
        self.assertIn('Cookies yt-dlp', msg_no_ck)
        self.assertNotIn('--cookies-from-browser', msg_no_ck)

        msg_with_ck = pipeline.format_ytdlp_error(bot_raw, has_cookies=True)
        self.assertIn('cookies đã hết hạn', msg_with_ck)

        msg_403 = pipeline.format_ytdlp_error('ERROR: HTTP Error 403: Forbidden')
        self.assertIn('HTTP 403', msg_403)

        msg_unavail = pipeline.format_ytdlp_error('ERROR: Video unavailable or private video')
        self.assertIn('không khả dụng', msg_unavail)

    def test_is_youtube_url_recognizes_public_links_only(self):
        self.assertTrue(t2v.is_youtube_url('https://www.youtube.com/watch?v=cyH8bLnCuho'))
        self.assertTrue(t2v.is_youtube_url('https://youtu.be/cyH8bLnCuho?t=10'))
        self.assertTrue(t2v.is_youtube_url('https://m.youtube.com/shorts/abc123'))
        self.assertFalse(t2v.is_youtube_url('https://www.douyin.com/video/123'))
        self.assertFalse(t2v.is_youtube_url('/tmp/local_video.mp4'))

    def test_call_gemini_serializes_file_data_uris(self):
        captured: dict[str, object] = {}

        def fake_post(url, payload, headers, stop, **kwargs):
            captured['url'] = url
            captured['payload'] = payload
            return {
                'candidates': [{'content': {'parts': [{'text': '{"ok": true}'}]}}],
            }

        with patch('pipeline._http_post_json', side_effect=fake_post):
            text, used_model = pipeline._call_gemini(
                'System prompt',
                'User prompt',
                'gemini-2.5-flash',
                'key-123',
                Event(),
                file_uris=['https://www.youtube.com/watch?v=cyH8bLnCuho'],
            )
        self.assertEqual(text, '{"ok": true}')
        self.assertEqual(used_model, 'gemini-2.5-flash')
        parts = captured['payload']['contents'][0]['parts']
        self.assertEqual(parts[0], {'fileData': {'fileUri': 'https://www.youtube.com/watch?v=cyH8bLnCuho'}})
        self.assertEqual(parts[1], {'text': 'User prompt'})

    def test_generate_storyboard_from_youtube_gemini_passes_file_uri(self):
        fake_json = json.dumps({
            'characters': 'Hero: young warrior in white robe',
            'scenes': [
                {'title': 'SCENE 1: Mở đầu', 'prompt': 'Wide mountain shot at dawn', 'narration': 'Bình minh trên đỉnh núi.'},
                {'title': 'SCENE 2: Xuất kiếm', 'prompt': 'Close-up glowing sword', 'narration': 'Lưỡi kiếm bừng sáng.'},
            ],
        })
        with patch('t2v._fetch_youtube_oembed_title', return_value='Hành trình kiếm khách'), \
                patch('t2v._call_gemini', return_value=(fake_json, 'gemini-2.5-flash')) as gem_mock:
            title, chars, scenes = t2v.generate_storyboard_from_youtube_gemini(
                'https://www.youtube.com/watch?v=cyH8bLnCuho',
                llm_api_key='gkey-test',
                llm_model='gemini-2.5-flash',
                scene_count='2',
                visual_style='cinematic',
                aspect_ratio='16:9',
                target_duration=6,
            )
        self.assertEqual(title, 'Hành trình kiếm khách')
        self.assertIn('young warrior', chars)
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0].narration, 'Bình minh trên đỉnh núi.')
        self.assertEqual(gem_mock.call_args.kwargs['file_uris'], ['https://www.youtube.com/watch?v=cyH8bLnCuho'])

    def test_build_storyboard_from_source_falls_back_to_gemini_direct_youtube(self):
        fake_scenes = [
            t2v.SceneCard(title='SCENE 1', prompt='Snowy village', narration='Ngôi làng phủ tuyết.'),
        ]
        logs: list[str] = []
        with patch('t2v.extract_script_from_source', side_effect=RuntimeError('YouTube đang yêu cầu xác minh không phải bot')), \
                patch('t2v.generate_storyboard_from_youtube_gemini', return_value=('Video mẫu', 'Hero: fox', fake_scenes)) as fb_mock:
            title, chars, scenes = t2v.build_storyboard_from_source(
                'https://www.youtube.com/watch?v=cyH8bLnCuho',
                llm_provider='gemini',
                llm_model='gemini-2.5-flash',
                llm_api_key='gkey-test',
                log=logs.append,
            )
        fb_mock.assert_called_once()
        self.assertEqual(title, 'Video mẫu')
        self.assertEqual(chars, 'Hero: fox')
        self.assertEqual(len(scenes), 1)
        self.assertTrue(any('Gemini' in m for m in logs))

        # Without Gemini key, raises clear Vietnamese error with guidance
        with patch('t2v.extract_script_from_source', side_effect=RuntimeError('YouTube đang yêu cầu xác minh không phải bot')):
            with self.assertRaisesRegex(RuntimeError, 'Gemini'):
                t2v.build_storyboard_from_source(
                    'https://www.youtube.com/watch?v=cyH8bLnCuho',
                    llm_provider='openai',
                    llm_api_key='groq-only',
                    gemini_fallback_api_key='',
                )


class DirectorPromptAndVoiceTests(unittest.TestCase):
    def test_select_scene_characters_filters_multi_cast_and_preserves_global_consistency(self):
        cast = (
            'Lục: 26 years old, sturdy man wearing a dark blue quilted vest.\n'
            'Mận: 20 years old, young pregnant woman wearing a dark brown tunic.\n'
            'Tám Cân: overweight man wearing a brown fedora, gold tooth.\n'
            'Cụ Khoan: 79-year-old frail elder with long white beard.\n'
            'Environment & Era: 1960s Northern Vietnam rural hillside at midnight under pale moonlight.\n'
            'Narrator Voice: Warm deep Northern Vietnamese male storyteller, measured eerie cadence.\n'
            'Visual style: Live-action 35mm Vietnamese period cinema, 24fps.'
        )
        # Scene with only Lục and Mận keeps them + global Environment/Narrator/Style, excludes Tám Cân & Cụ Khoan
        s_pair = t2v._select_scene_characters(cast, 'Lục grips a lantern while guiding Mận up the misty hill.')
        self.assertIn('Lục:', s_pair)
        self.assertIn('Mận:', s_pair)
        self.assertIn('Environment & Era:', s_pair)
        self.assertIn('Narrator Voice:', s_pair)
        self.assertIn('Visual style:', s_pair)
        self.assertNotIn('Tám Cân', s_pair)
        self.assertNotIn('Cụ Khoan', s_pair)

        # Pure establishing shot with no named characters keeps global environment/narrator/style only
        s_hill = t2v._select_scene_characters(cast, 'Low-angle tracking shot over a misty hill as mimosa leaves fold shut.')
        self.assertIn('Environment & Era:', s_hill)
        self.assertIn('Visual style:', s_hill)
        self.assertNotIn('Lục:', s_hill)
        self.assertNotIn('Tám Cân', s_hill)

    def test_format_scene_prompt_emits_all_10_sections_native_voice_and_silent_mode(self):
        cast = (
            'Lục: 26yo sturdy man in dark blue quilted vest.\n'
            'Mận: 20yo pregnant woman in dark brown tunic.\n'
            'Tám Cân: man in brown fedora.\n'
            'Visual style: Ultra-realistic cinematic film photography, 24fps.'
        )
        card = t2v.SceneCard(
            title='SCENE 1: Đêm trên đồi trinh nữ',
            prompt='[0.0s-4.0s] Ultra-realistic cinematic film photography of Lục stepping carefully through midnight mist, mimosa leaves folding shut. [4.0s-8.0s] Camera pushes in as Lục whispers urgently to Mận.',
            narration='Mận, nắm chặt tay anh... đừng quay lại nhìn.',
            voice_direction="Lục thoại trực tiếp khớp khẩu hình, thì thầm gấp gáp, nhấn 'đừng quay lại' · SFX: gió đêm, lá trinh nữ khép lại",
            duration=8,
        )
        muse_prompt = t2v.format_scene_prompt_for_web(
            card, characters=cast, aspect_ratio='16:9', duration=8, include_voice=True,
        )
        # All 10 mandatory headings present in order
        for num, label in t2v.DIRECTOR_PROMPT_SECTIONS:
            self.assertIn(f'{num}. {label}:', muse_prompt)
        # Static photo wording sanitized outside Negative Constraints
        parsed = t2v.parse_director_sections(muse_prompt)
        self.assertEqual(len(parsed), 10)
        pos_body = '\n'.join(v for k, v in parsed.items() if k != 9)
        self.assertNotIn('film photography', pos_body.lower())
        self.assertIn('live-action 35mm cinema motion footage', pos_body)
        # Verbatim Vietnamese dialogue, emphasis & lip-sync vs off-screen rule preserved
        self.assertIn('Mận, nắm chặt tay anh... đừng quay lại nhìn.', parsed[7])
        self.assertIn("nhấn 'đừng quay lại'", parsed[7])
        self.assertIn('off-screen narrator voice-over', parsed[7])
        self.assertIn('Lục:', parsed[3])
        self.assertNotIn('Tám Cân:', parsed[3])
        self.assertIn('No static images', parsed[9])
        self.assertIn('no slideshow effect', parsed[9])
        self.assertIn('Duration: 8s', parsed[10])
        self.assertIn('24fps fluid live-action cinematic video', parsed[10])
        # Formatted output must pass the 11-point Quality Audit!
        au = t2v.audit_director_prompt(muse_prompt, narration=card.narration, duration=8, include_voice=True)
        self.assertTrue(au['passed'], f'Expected formatted prompt to pass audit: {au}')
        self.assertEqual(au['sections_found'], 10)

        # Silent visual-only mode on a pre-structured 10-section prompt scrubs voice & enforces silent sections 7, 9, 10
        structured_card = t2v.SceneCard(
            title='SCENE 2',
            prompt=muse_prompt,
            narration=card.narration,
            duration=8,
        )
        silent_prompt = t2v.format_scene_prompt_for_web(
            structured_card, characters=cast, aspect_ratio='16:9', duration=8, include_voice=False,
        )
        silent_parsed = t2v.parse_director_sections(silent_prompt)
        self.assertEqual(len(silent_parsed), 10)
        self.assertNotIn('Mận, nắm chặt tay anh', silent_prompt)
        self.assertIn('strictly NO spoken dialogue', silent_parsed[7])
        self.assertIn('keep mouths closed', silent_parsed[7])
        self.assertIn('no spoken dialogue', silent_parsed[9].lower())
        self.assertIn('no spoken dialogue', silent_parsed[10].lower())

    def test_storyboard_system_prompt_enforces_10_sections_6_roles_and_11_point_audit(self):
        p_voice = t2v._storyboard_system_prompt('6', 'cinematic', '16:9', 10, native_voice=True)
        self.assertIn('6 vai trò', p_voice)
        self.assertIn('Tính chính xác của kịch bản', p_voice)
        self.assertIn('Single continuous shot', p_voice)
        self.assertIn('Multi-shot sequence', p_voice)
        self.assertIn('KIỂM ĐỊNH CHẤT LƯỢNG BẮT BUỘC', p_voice)
        self.assertIn('khớp khẩu hình', p_voice.lower() if 'khớp khẩu hình' in p_voice.lower() else 'đồng bộ khẩu hình')
        self.assertIn('KHÔNG mấp máy môi', p_voice)
        for num, label in t2v.DIRECTOR_PROMPT_SECTIONS:
            self.assertIn(f'{num}. {label}:', p_voice)

        p_silent = t2v._storyboard_system_prompt('6', 'cinematic', '16:9', 10, native_voice=False)
        self.assertIn('strictly NO spoken dialogue', p_silent)
        self.assertNotIn('Native Vietnamese voice-over', p_silent)

    def test_audit_director_prompt_catches_static_terms_shot_conflict_and_speech_overflow(self):
        # 1. Sample template scenes must pass the 11-point audit with high scores
        _, sample_scenes = t2v.parse_prompt_txt(t2v.SAMPLE_PROMPT_TEMPLATE, default_duration=8)
        self.assertEqual(len(sample_scenes), 3)
        for sc in sample_scenes:
            au = t2v.audit_director_prompt(sc.prompt, narration=sc.narration, duration=sc.duration, include_voice=True)
            self.assertTrue(au['passed'], f'Sample scene failed audit: {sc.title} -> {au}')
            self.assertEqual(au['sections_found'], 10)
            self.assertEqual(au['shot_mode'], 'single_continuous')

        # 2. Static photography prompt fails with clear issues
        bad_static = t2v.audit_director_prompt(
            'Ultra-realistic cinematic film photography of a misty hill at midnight.',
            narration='Đêm khuya thanh vắng.',
            duration=8,
            include_voice=True,
        )
        self.assertFalse(bad_static['passed'])
        self.assertLess(bad_static['score'], 60)
        self.assertTrue(any('ảnh tĩnh' in x for x in bad_static['issues']))

        # 3. Contradictory Single continuous shot + Multi-shot sequence is flagged as conflict
        conflict_prompt = sample_scenes[0].prompt.replace(
            '6. Camera Direction: Single continuous shot;',
            '6. Camera Direction: Single continuous shot combined with Multi-shot sequence;',
        )
        bad_conflict = t2v.audit_director_prompt(
            conflict_prompt, narration=sample_scenes[0].narration, duration=8, include_voice=True,
        )
        self.assertFalse(bad_conflict['passed'])
        self.assertEqual(bad_conflict['shot_mode'], 'conflict')
        self.assertTrue(any('Mâu thuẫn' in x for x in bad_conflict['issues']))

        # 4. Very long Vietnamese speech on a 5s shot flags duration overflow
        long_vi = (
            'Đêm nay trăng sáng vằng vặc trên đồi trinh nữ, từng bước chân của Lục và Mận vang lên giòn tan trên sỏi đá '
            'khi sương lạnh tràn về khắp thung lũng mờ ảo phía sau lưng hai người.'
        )
        est = t2v.estimate_vietnamese_speech_seconds(long_vi)
        self.assertGreater(est, 12.0)
        overflow_au = t2v.audit_director_prompt(sample_scenes[0].prompt, narration=long_vi, duration=5, include_voice=True)
        self.assertTrue(any('dài hơn thời lượng cảnh' in x for x in overflow_au['issues']))

    def test_parse_storyboard_json_coerces_dict_sections_and_auto_extends_speech_duration(self):
        long_line = (
            'Trong đêm rằm tĩnh mịch trên sườn đồi đầy sương trắng, Lục nắm chặt bàn tay run rẩy của Mận, '
            'khẽ nhắc vợ bước thật chậm qua những khóm trinh nữ đang khép lá vì gió lạnh.'
        )
        fake_raw = json.dumps({
            'video_title': 'Đồi Trinh Nữ',
            'characters_description': 'Lục: 26yo man.\nEnvironment & Era: 1960s rural hill.',
            'scenes': [{
                'title': 'SCENE 1: Đêm sương trên đồi',
                'prompt_sections': {
                    '1': 'Opening suspense beat on the misty hillside.',
                    '2': 'Live-action 35mm cinema motion footage, cool moonlight palette.',
                    '3': 'Lục and Mận climbing the damp dirt path under moonlight.',
                    '4': f'[0.0s-8.0s] Lục guides Mận forward as mimosa leaves fold; narrator speaks: "{long_line}"',
                    '5': 'Steady footsteps bending wet grass, billowing fog, folding mimosa leaves.',
                    '6': 'Single continuous shot; low-angle tracking shot moving beside them with soft parallax.',
                    '7': f'Off-screen Northern Vietnamese narrator (characters keep mouths closed): "{long_line}" SFX: wind, rustling leaves.',
                    '8': 'Pair rounds the ridge toward the lantern glow ahead.',
                    '9': 'No static image, no slideshow, no unintended lip movement, no on-screen text.',
                    '10': 'Duration: 15s; Aspect ratio: 16:9; Single continuous shot; 24fps live-action video.',
                },
                'narration': long_line,
                'voice_direction': 'Thuyết minh ngoài khung hình · SFX: gió đêm',
                'duration': 6,  # intentionally too short for long_line -> must auto-extend!
            }],
        }, ensure_ascii=False)
        logs: list[str] = []
        title, chars, scenes = t2v._parse_storyboard_json(
            fake_raw, target_duration=6, used='gemini-2.5-flash', native_voice=True, log=logs.append,
        )
        self.assertEqual(title, 'Đồi Trinh Nữ')
        self.assertEqual(len(scenes), 1)
        self.assertIn('1. Scene Context:', scenes[0].prompt)
        self.assertIn('10. Technical Specifications:', scenes[0].prompt)
        # Duration automatically extended so Vietnamese narration is never rushed/truncated
        self.assertGreaterEqual(scenes[0].duration, 14)
        self.assertTrue(any('Kiểm định chất lượng: 1/1 đạt chuẩn' in m for m in logs))

    def test_enhance_scenes_with_director_ai_rewrites_static_scene_to_10_section_standard(self):
        _, sample_scenes = t2v.parse_prompt_txt(t2v.SAMPLE_PROMPT_TEMPLATE, default_duration=8)
        ten_sec_prompt = sample_scenes[0].prompt
        scenes = [
            t2v.SceneCard(
                title='SCENE 1: Đồi trinh nữ',
                prompt='Ultra-realistic cinematic film photography of a misty hill at midnight.',
                narration='Đêm rằm trên đồi trinh nữ lạnh buốt.',
                duration=8,
            ),
        ]
        fake_resp = json.dumps({
            'characters_description': 'Lục: 26yo sturdy man in dark blue vest.\nEnvironment & Era: 1960s misty hill.\nVisual style: Live-action 35mm Vietnamese cinema.',
            'scenes': [{
                'index': 0,
                'title': 'SCENE 1: Bước chân trên đồi trinh nữ',
                'prompt': ten_sec_prompt,
                'narration': sample_scenes[0].narration,
                'voice_direction': 'Thuyết minh ngoài khung hình · SFX: gió đêm, lá trinh nữ khép lại',
                'duration': 8,
            }],
        }, ensure_ascii=False)
        with patch('t2v._call_gemini', return_value=(fake_resp, 'gemini-2.5-flash')):
            new_chars, updated = t2v.enhance_scenes_with_director_ai(
                'Old chars', scenes, indices=[0], target_duration=8, native_voice=True,
                llm_provider='gemini', llm_api_key='gkey',
            )
        self.assertIn('Live-action 35mm Vietnamese cinema', new_chars)
        self.assertIn('1. Scene Context:', updated[0].prompt)
        self.assertIn('7. Voice & Sound Direction:', updated[0].prompt)
        self.assertIn('10. Technical Specifications:', updated[0].prompt)
        self.assertIn('lá trinh nữ khép lại', updated[0].voice_direction)
        au = t2v.audit_director_prompt(updated[0].prompt, narration=updated[0].narration, duration=updated[0].duration, include_voice=True)
        self.assertTrue(au['passed'])


if __name__ == '__main__':
    unittest.main()



