"""GitHub Windows tests. Use only synthetic clips and the runner's disposable cache."""
from __future__ import annotations

import json
import os
import socket
import subprocess
import sys
import tempfile
import wave
from pathlib import Path
from threading import Event
from unittest.mock import patch

import pipeline
from pipeline import Config, Pipeline, RATE, Segment, model_environment, tool
from supervisor import VideoJob


def check_wav(path, rate):
    with wave.open(str(path), 'rb') as stream:
        assert stream.getnchannels() == 1 and stream.getsampwidth() == 2, path
        assert stream.getframerate() == rate, path
        frames = stream.getnframes()
        assert frames > rate // 10 and any(stream.readframes(frames)), path
        return frames


def source_video(folder, *, chinese=False):
    source = folder / 'Video mẫu.mp4'
    if chinese:
        from huggingface_hub import hf_hub_download
        name = 'zh/zh_CN/huayan/medium/zh_CN-huayan-medium.onnx'
        files = [hf_hub_download(pipeline.VOICE_REPOSITORY, name + suffix, revision=pipeline.VOICE_REVISION)
                 for suffix in ('', '.json')]
        speaker = pipeline._piper().PiperVoice.load(files[0], config_path=files[1])
        audio = folder / 'mandarin.wav'
        with wave.open(str(audio), 'wb') as out:
            speaker.synthesize_wav('大家好，欢迎来到我们的学校。今天天气很好，谢谢你的帮助。', out)
        sound = ['-i', str(audio)]
    else:
        sound = ['-f', 'lavfi', '-i', 'sine=frequency=300:duration=3']
    # Keep the fixed test exactly 30 frames, independent of AAC encoder padding.
    duration = 20 if chinese else 3
    subprocess.run([tool('ffmpeg'), '-v', 'error', '-y', '-f', 'lavfi', '-i', f'color=s=160x90:r=10:d={duration}',
                    *sound, '-shortest', '-c:v', 'libx264', '-pix_fmt', 'yuv420p', '-c:a', 'aac', str(source)],
                   check=True, timeout=60)
    return source


def check_output(dest, config):
    meta = json.loads((dest / 'voice.json').read_text(encoding='utf-8'))
    assert (meta['voice'], meta['speaker_id']) == (config.voice, config.speaker_id), meta
    frames = check_wav(dest / 'voice_vi.wav', RATE)
    src = subprocess.check_output([tool('ffprobe'), '-v', 'error', '-select_streams', 'v:0',
                                   '-show_entries', 'stream=duration', '-of', 'json', config.source], timeout=60)
    duration = float(json.loads(src)['streams'][0]['duration'])
    print(f'Source video: {duration}s. Voice WAV: {frames} frames at {RATE} Hz.')
    assert frames == round(duration * RATE), (frames, duration, RATE)
    for language in ('zh', 'vi'):
        content = (dest / f'subtitle_{language}.srt').read_text(encoding='utf-8-sig')
        assert '-->' in content and content.splitlines()[2].strip(), content
    for name in ('video_vi_clean.mp4', 'video_vi_sub.mp4'):
        media = dest / name
        result = subprocess.check_output([tool('ffprobe'), '-v', 'error', '-show_streams',
                                          '-of', 'json', str(media)], timeout=60)
        streams = json.loads(result)['streams']
        assert {'video', 'audio'} <= {s['codec_type'] for s in streams}, media
        for stream in streams:
            assert abs(float(stream['duration']) - duration) <= 0.11, (name, stream['duration'], duration)
        subprocess.run([tool('ffmpeg'), '-v', 'error', '-xerror', '-i', str(media), '-f', 'null', '-'],
                       timeout=60, check=True)
    assert not (dest / '_work').exists()
    print('Verified WAV + SRT + both MP4 files:', meta)


def test_all_speakers(folder):
    count = 0
    for spec in pipeline.VOICES:
        model = pipeline.load_voice(spec.key, 0, print)
        for speaker in range(spec.speakers):
            sample = folder / 'sample.wav'
            pipeline.synthesize_voice(model, speaker, 'Xin chào Việt Nam.', sample)
            check_wav(sample, spec.rate)
            count += 1
        print('Verified all speakers:', spec.label, spec.speakers)
        del model
    assert count == 67


def test_cached_render(folder):
    class FixedText(Pipeline):
        def transcribe(self, audio, duration):
            return [Segment(0.2, 2.7, '你好')]

        def translate(self, rows):
            rows[0].vi = 'Xin chào Việt Nam.'

    source = source_video(folder)
    with patch.object(socket.socket, 'connect', side_effect=AssertionError('Unexpected network access')) as connect:
        for spec in pipeline.VOICES:
            cfg = Config(str(source), folder, voice=spec.key, speaker_id=spec.speakers - 1, keep_music=False)
            dest = FixedText(cfg, print, lambda p: None, Event()).run()
            check_output(dest, cfg)
            assert 'Xin chào Việt Nam.' in (dest / 'subtitle_vi.srt').read_text(encoding='utf-8-sig')
            assert check_wav(dest / 'voice_vi.wav', RATE) == RATE * 3
        connect.assert_not_called()


def test_full_job(folder):
    source = source_video(folder, chinese=True)
    for offline, idx in ((False, 0), (True, 2)):
        os.environ['HF_HUB_OFFLINE'] = '1' if offline else '0'
        spec = pipeline.VOICES[idx]
        config = Config(str(source), folder, voice=spec.key, speaker_id=spec.speakers - 1,
                        whisper='base', keep_music=not offline)
        print('Synthetic Mandarin video, HF_HUB_OFFLINE =', offline)
        job = VideoJob(config, print, lambda p: None, Event(), print)
        try:
            dest = job.run()
        except Exception:
            if job.dest and (job.dest / 'worker.log').is_file():
                print((job.dest / 'worker.log').read_text(encoding='utf-8', errors='replace')[-3500:])
            raise
        check_output(dest, config)
        rows = json.loads((dest / 'transcript.json').read_text(encoding='utf-8'))
        assert any(r['zh'] != r['vi'] and r['vi'].strip() for r in rows), rows
        assert (dest / 'background.wav').exists() == config.keep_music


if __name__ == '__main__':
    model_environment()
    with tempfile.TemporaryDirectory(prefix='DoRa kiểm thử ') as tmp:
        case = sys.argv[1]
        if case == 'offline':
            assert os.environ.get('HF_HUB_OFFLINE') == '1'
        {'all': test_all_speakers, 'offline': test_cached_render, 'full': test_full_job}[case](Path(tmp))
