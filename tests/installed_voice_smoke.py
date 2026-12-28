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
import webview
import webui
import webui_html
from vieneu import Vieneu

assert callable(Vieneu)
assert callable(webview.create_window)
assert Path(sys.executable).resolve().parent == root / 'runtime'
assert all(Path(module.__file__).resolve().parent == root / 'app' for module in (app, pipeline, webui, webui_html))
assert updater.local_runtime_version(root) == updater.RUNTIME_VERSION
for binary in ('ffmpeg', 'ffprobe'):
    assert Path(pipeline.tool(binary)).resolve().parent == root / 'tools' / 'bin'

_backend = webui.DoRaBackend(check_updates_on_start=False)
try:
    assert _backend.get_catalog()['app_version'] == updater.APP_VERSION
    assert 'DoRa Studio VIP PRO' in webui_html.render_vip_pro_html(_backend.token)
finally:
    _backend.shutdown()
print('Installed app verified, WebView2 backend & HTML shell OK')

with tempfile.TemporaryDirectory(prefix='Giọng mẫu ') as folder:
    folder_path = Path(folder)
    # 1. Verify Piper selection and offline synthesis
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
    model = pipeline.load_voice(selection['voice'], selection['speaker_id'], print)
    audio = folder_path / 'sample.wav'
    frames = pipeline.synthesize_voice(model, selection['speaker_id'], pipeline.PREVIEW_TEXT, audio)
    with wave.open(str(audio), 'rb') as sample:
        assert frames > 1600 and any(sample.readframes(frames))
    print('Installed app verified, VIVOS speaker 65:', frames, 'frames')

    # 2. Verify VieNeu custom voice enrollment + UI selection using the real generated WAV
    prev_data = pipeline.DATA
    pipeline.DATA = folder_path / 'data'
    try:
        window2 = app.App()
        try:
            window2.withdraw()
            window2.update_idletasks()
            window2._import_custom_voice(audio, name='Giọng kiểm thử')
            v_opts = window2._voice_options()
            assert v_opts['tts_provider'] == 'vieneu'
            assert v_opts['tts_voice'].startswith('clone:')
            assert v_opts['vieneu_mode'] == 'v3turbo'
            created_id = v_opts['tts_voice']
        finally:
            window2.close()
        assert pipeline.delete_custom_voice(created_id)
        print('Installed app verified, VieNeu custom voice enrollment & UI OK')
    finally:
        pipeline.DATA = prev_data
