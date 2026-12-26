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
                             ('gemini_omni', '16:9', 6, '720p'))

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


if __name__ == '__main__':
    unittest.main()
