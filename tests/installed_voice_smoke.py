"""Check the installed Windows app without importing code from the checkout."""
from pathlib import Path
import sys
import tempfile
import wave

root = Path(sys.argv[1]).resolve()
sys.path.insert(0, str(root / 'app'))

import app
import pipeline
import updater

assert Path(sys.executable).resolve().parent == root / 'runtime'
assert all(Path(module.__file__).resolve().parent == root / 'app' for module in (app, pipeline))
assert updater.local_runtime_version(root) == updater.RUNTIME_VERSION
for binary in ('ffmpeg', 'ffprobe'):
    assert Path(pipeline.tool(binary)).resolve().parent == root / 'tools' / 'bin'

window = app.App()
try:
    window.withdraw()
    window.update_idletasks()
    window.voice_menu.current(2)
    window._voice_changed()
    window.speaker_menu.current(64)
    selection = window._voice_options()
    assert selection == {'voice': 'vi_VN-vivos-x_low', 'speaker_id': 64, 'voice_speed': 1.0}
finally:
    window.close()

pipeline.model_environment()
with tempfile.TemporaryDirectory(prefix='Giọng mẫu ') as folder:
    model = pipeline.load_voice(selection['voice'], selection['speaker_id'], print)
    audio = Path(folder) / 'sample.wav'
    frames = pipeline.synthesize_voice(model, selection['speaker_id'], pipeline.PREVIEW_TEXT, audio)
    with wave.open(str(audio), 'rb') as sample:
        assert frames > 1600 and any(sample.readframes(frames))
    print('Installed app verified, VIVOS speaker 65:', frames, 'frames')
