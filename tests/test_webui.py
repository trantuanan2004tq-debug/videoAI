"""Tests for the DoRa Studio v3.0 VIP PRO WebView2 backend, API server, and offline HTML shell."""
from __future__ import annotations

import json
import re
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import app
import pipeline
import t2v
import webui
import webui_html
from version import APP_VERSION, PATCH_FILES, RUNTIME_VERSION


class WebUIServerTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory(prefix='dora-webui-test-')
        self.tmp_dir = Path(self._tmp.name)
        self._orig_data = pipeline.DATA
        self._orig_webui_data = webui.DATA
        self._orig_app_data = app.DATA
        data_dir = self.tmp_dir / 'data'
        data_dir.mkdir(parents=True, exist_ok=True)
        pipeline.DATA = data_dir
        webui.DATA = data_dir
        app.DATA = data_dir

        self.backend = webui.DoRaBackend(check_updates_on_start=False)
        self.server, self.base_url = webui.start_local_server(self.backend, webui_html.render_vip_pro_html)

    def tearDown(self):
        self.backend.shutdown()
        self.server.shutdown()
        self.server.server_close()
        pipeline.DATA = self._orig_data
        webui.DATA = self._orig_webui_data
        app.DATA = self._orig_app_data
        self._tmp.cleanup()

    def _req(self, path: str, *, method: str = 'GET', body: dict | None = None, token: str | None = 'USE_VALID'):
        url = self.base_url.rstrip('/') + path
        headers = {}
        if token == 'USE_VALID':
            headers['X-DoRa-Token'] = self.backend.token
        elif token:
            headers['X-DoRa-Token'] = token
        data = None
        if body is not None:
            data = json.dumps(body).encode('utf-8')
            headers['Content-Type'] = 'application/json'
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, resp.headers, resp.read()

    def test_offline_html_has_no_external_cdns_and_all_pages(self):
        html = webui_html.render_vip_pro_html('tok-123')
        self.assertIn('window.__DORA_TOKEN__ = "tok-123"', html)
        # Ensure zero external script/stylesheet links so the desktop app launches 100% offline.
        self.assertIsNone(re.search(r'<script[^>]+src\s*=\s*["\']https?://', html, re.I))
        self.assertIsNone(re.search(r'<link[^>]+href\s*=\s*["\']https?://', html, re.I))
        for page_id in ('page-dub', 'page-t2v', 'page-voice', 'page-ai', 'page-vault'):
            self.assertIn(f'id="{page_id}"', html)
        for modal_id in ('modal-player', 'modal-review', 'modal-mic', 'modal-update', 'modal-guide'):
            self.assertIn(f'id="{modal_id}"', html)

    def test_version_and_patch_files_include_webui_modules(self):
        self.assertIn('webui.py', PATCH_FILES)
        self.assertIn('webui_html.py', PATCH_FILES)
        self.assertTrue(APP_VERSION.startswith('3.'))
        self.assertGreaterEqual(int(RUNTIME_VERSION), 5)

    def test_index_and_auth_enforcement(self):
        status, headers, raw = self._req('/', token=None)
        self.assertEqual(status, 200)
        self.assertIn('text/html', headers.get('Content-Type', ''))
        self.assertIn(self.backend.token, raw.decode('utf-8'))

        # Missing or wrong token must be rejected with 403.
        with self.assertRaises(urllib.error.HTTPError) as ctx1:
            self._req('/api/state', token=None)
        self.assertEqual(ctx1.exception.code, 403)

        with self.assertRaises(urllib.error.HTTPError) as ctx2:
            self._req('/api/settings', method='POST', body={'mask': 10}, token='wrong-token')
        self.assertEqual(ctx2.exception.code, 403)

        status, _, body = self._req('/api/catalog')
        self.assertEqual(status, 200)
        cat = json.loads(body)
        self.assertEqual(cat['app_version'], APP_VERSION)
        self.assertEqual(len(cat['pipeline_steps']), 5)
        self.assertEqual(len(cat['presets']), 3)

    def test_settings_presets_and_queue_api(self):
        # Update settings & verify persistence
        status, _, body = self._req('/api/settings', method='POST', body={'mask': 16, 'music': 42.0, 'burn': False})
        self.assertEqual(status, 200)
        updated = json.loads(body)['settings']
        self.assertEqual(updated['mask'], 16)
        self.assertEqual(updated['music'], 42.0)
        self.assertFalse(updated['burn'])

        # Apply preset
        status, _, body = self._req('/api/preset', method='POST', body={'key': 'max'})
        self.assertEqual(status, 200)
        p_set = json.loads(body)['settings']
        self.assertEqual(p_set['whisper'], 'medium')
        self.assertTrue(p_set['review_subtitles'])

        # Queue add, deduplicate, remove, clear
        text = 'https://www.youtube.com/watch?v=abc123\nhttps://www.douyin.com/video/999\nhttps://www.youtube.com/watch?v=abc123'
        _, _, body = self._req('/api/queue/add', method='POST', body={'text': text})
        added = json.loads(body)['added']
        self.assertEqual(len(added), 2)
        self.assertEqual(added[0]['kind'], 'YouTube')
        self.assertEqual(added[1]['kind'], 'Douyin')

        self._req('/api/queue/remove', method='POST', body={'id': added[0]['id']})
        _, _, st_raw = self._req('/api/state')
        self.assertEqual(len(json.loads(st_raw)['queue']), 1)

        self._req('/api/queue/clear', method='POST', body={})
        _, _, st_raw = self._req('/api/state')
        self.assertEqual(json.loads(st_raw)['queue'], [])

    def test_storyboard_crud_clips_export_and_project_roundtrip(self):
        self._req('/api/t2v/scene/add', method='POST', body={})
        self._req('/api/t2v/scene/add', method='POST', body={})
        self._req('/api/t2v/sync', method='POST', body={
            'source_url': 'https://www.youtube.com/watch?v=test99',
            'characters': 'Hero: young swordsman in blue robe',
            'scenes': [
                {'title': 'Mở đầu', 'prompt': 'Lantern street dusk', 'narration': 'Khi màn đêm buông xuống.', 'duration': 6},
                {'title': 'Cao trào', 'prompt': 'Sword glow in bamboo forest', 'narration': 'Ánh kiếm lóe sáng.', 'duration': 8},
            ],
        })
        self._req('/api/t2v/scene/move', method='POST', body={'index': 0, 'delta': 1})
        _, _, st_raw = self._req('/api/state')
        scenes = json.loads(st_raw)['t2v']['scenes']
        self.assertEqual([s['title'] for s in scenes], ['Cao trào', 'Mở đầu'])

        # Copy scene prompt formatting
        with mock.patch('webui._clipboard_set', return_value=True):
            _, _, cp_raw = self._req('/api/t2v/scene/copy', method='POST', body={'index': 0})
        copied = json.loads(cp_raw)['text']
        self.assertIn('Sword glow in bamboo forest', copied)
        self.assertIn('young swordsman', copied)

        # Batch match clips
        c1 = self.tmp_dir / 'scene_1.mp4'
        c2 = self.tmp_dir / 'scene_2.mp4'
        c1.write_bytes(b'\x00' * 128)
        c2.write_bytes(b'\x00' * 128)
        res = self.backend.t2v_import_clips_batch([str(c2), str(c1)])
        self.assertEqual(res['matched'], 2)
        self.assertTrue(res['scenes'][0]['has_video'])
        self.assertEqual(Path(res['scenes'][0]['video_path']).name, 'scene_1.mp4')

        # Clean export & full project save/load
        clean_txt = self.tmp_dir / 'clean.txt'
        with mock.patch('webui._clipboard_set', return_value=True):
            self.backend.t2v_export_txt(str(clean_txt), clean_only=True)
        self.assertIn('Sword glow in bamboo forest', clean_txt.read_text(encoding='utf-8'))

        proj_file = self.tmp_dir / 'proj.json'
        self.backend.t2v_save_project_file(str(proj_file))
        self.backend.t2v_clear_scenes()
        self.assertEqual(len(self.backend.t2v_scenes), 0)
        loaded = self.backend.t2v_load_project_file(str(proj_file))
        self.assertEqual(loaded['count'], 2)
        self.assertEqual(self.backend.t2v_characters, 'Hero: young swordsman in blue robe')

    def test_media_range_streaming_and_isolation(self):
        sample = self.tmp_dir / 'clip.mp4'
        payload = b'0123456789ABCDEF'
        sample.write_bytes(payload)
        url = self.backend.media_url(sample)
        self.assertTrue(url.startswith('/media/'))

        # Full GET (200) via query token
        req_full = urllib.request.Request(self.base_url.rstrip('/') + url)
        with urllib.request.urlopen(req_full, timeout=5) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.read(), payload)

        # Range GET (206)
        req_rng = urllib.request.Request(self.base_url.rstrip('/') + url, headers={'Range': 'bytes=4-9'})
        with urllib.request.urlopen(req_rng, timeout=5) as resp:
            self.assertEqual(resp.status, 206)
            self.assertEqual(resp.headers.get('Content-Range'), f'bytes 4-9/{len(payload)}')
            self.assertEqual(resp.read(), b'456789')

        # Unregistered media ID must return 404
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._req('/media/does-not-exist')
        self.assertEqual(ctx.exception.code, 404)

    def test_bilingual_subtitle_review_pause_and_resume(self):
        dest = self.tmp_dir / 'job_review'
        dest.mkdir(parents=True, exist_ok=True)
        pipeline.Pipeline.save_translated(dest, [
            pipeline.Segment(0.0, 2.0, '师父好', 'Chào sư phụ cũ'),
            pipeline.Segment(2.0, 4.0, '走吧', 'Đi thôi cũ'),
        ])
        outcome: dict[str, object] = {}

        def _worker():
            outcome['approved'] = self.backend._request_subtitle_review(dest, 1, 1)

        t = threading.Thread(target=_worker, daemon=True)
        t.start()
        deadline = time.monotonic() + 3.0
        review_payload = None
        while time.monotonic() < deadline:
            _, _, raw = self._req('/api/state')
            review_payload = json.loads(raw)['dub']['review']
            if review_payload:
                break
            time.sleep(0.05)
        self.assertIsNotNone(review_payload)
        self.assertEqual(len(review_payload['rows']), 2)

        self._req('/api/dub/review', method='POST', body={
            'approved': True,
            'rows': ['Kính chào Sư phụ!', 'Chúng ta đi thôi!'],
        })
        t.join(timeout=3.0)
        self.assertFalse(t.is_alive())
        self.assertTrue(outcome.get('approved'))
        saved = pipeline.Pipeline._read_rows(dest / 'transcript.json')
        self.assertEqual([r.vi for r in saved], ['Kính chào Sư phụ!', 'Chúng ta đi thôi!'])

    def test_app_main_falls_back_cleanly_when_webview_unavailable(self):
        with mock.patch.dict('os.environ', {'DORA_UI': ''}, clear=False), \
             mock.patch('webui.run_webui', side_effect=RuntimeError('No WebView2')), \
             mock.patch.object(app, '_enable_windows_polish') as m_pol, \
             mock.patch.object(app, 'App') as m_app:
            app.main()
            m_pol.assert_called_once()
            m_app.return_value.mainloop.assert_called_once()

    def test_state_revision_short_circuit_and_embedded_post_state(self):
        # Wait briefly for background _probe_telemetry thread to settle so rev doesn't bump mid-assertion on slow CI.
        deadline = time.monotonic() + 2.0
        while self.backend.gpu_label == 'Đang kiểm tra…' and time.monotonic() < deadline:
            time.sleep(0.02)
        _, _, raw1 = self._req('/api/state')
        st1 = json.loads(raw1)
        rev1 = st1['rev']
        self.assertGreaterEqual(rev1, 1)

        # Polling with the same revision must short-circuit with minimal payload
        _, _, raw_same = self._req(f'/api/state?rev={rev1}')
        same = json.loads(raw_same)
        self.assertTrue(same.get('unchanged'))
        self.assertEqual(same.get('rev'), rev1)

        # Mutating settings must bump revision and return updated state in the same POST response
        _, _, post_raw = self._req('/api/settings', method='POST', body={'mask': 12})
        post_data = json.loads(post_raw)
        self.assertIn('state', post_data)
        rev2 = post_data['state']['rev']
        self.assertGreater(rev2, rev1)
        self.assertEqual(post_data['state']['settings']['mask'], 12)

        # Polling with stale rev1 must now return full updated state (not unchanged)
        _, _, raw_stale = self._req(f'/api/state?rev={rev1}')
        stale = json.loads(raw_stale)
        self.assertNotIn('unchanged', stale)
        self.assertEqual(stale['rev'], rev2)

    def test_html_avoids_webview2_lag_antipatterns(self):
        html = webui_html.render_vip_pro_html('tok-perf')
        self.assertNotIn('backdrop-filter', html)
        self.assertIsNone(re.search(r'transition\s*:\s*all\b', html))
        self.assertNotIn('startSpectrumLoop', html)
        self.assertIn('syncSpectrumLoop', html)
        self.assertIn('/api/state?rev=', html)

    def test_t2v_read_script_error_resets_progress_and_sets_failed(self):
        self.backend.update_settings({
            'translator': 'gemini',
            'providers': {'gemini': {'api_key': 'fake-key'}},
        })
        self.backend.sync_t2v_board({'source_url': 'https://www.youtube.com/watch?v=cyH8bLnCuho'})
        with mock.patch('webui.build_storyboard_from_source', side_effect=RuntimeError('YouTube chặn IP tạm thời')):
            self.backend.t2v_start_read_script()
            if self.backend.t2v_worker:
                self.backend.t2v_worker.join(timeout=3.0)
        st = self.backend.get_state()['t2v']
        self.assertFalse(st['busy'])
        self.assertTrue(st['failed'])
        self.assertEqual(st['progress'], 0.0)
        self.assertIn('YouTube chặn IP tạm thời', st['status'])

    def test_t2v_director_voice_mode_and_enhance_endpoint(self):
        self.backend.update_settings({
            'translator': 'gemini',
            'providers': {'gemini': {'api_key': 'fake-key'}},
        })
        self._req('/api/t2v/settings', method='POST', body={
            'native_voice_prompt': True, 'add_narration': False, 'orig_audio_vol': 1.0, 'duration': 10,
        })
        self._req('/api/t2v/sync', method='POST', body={
            'characters': 'Lục: 26yo man in blue vest.\nMận: 20yo woman in brown tunic.\nTám Cân: man in fedora.\nVisual style: Live-action 35mm cinema.',
            'scenes': [{
                'title': 'SCENE 1: Đồi đêm',
                'prompt': '[0-5s] Tracking shot of Lục guiding Mận up a misty hill.',
                'narration': 'Đi cẩn thận nhé Mận.',
                'voice_direction': "Lục thì thầm ấm áp, nhấn 'cẩn thận' · SFX: gió đêm",
                'duration': 10,
            }],
        })
        with mock.patch('webui._clipboard_set', return_value=True):
            _, _, cp_raw = self._req('/api/t2v/scene/copy', method='POST', body={'index': 0})
        cp = json.loads(cp_raw)
        self.assertTrue(cp['include_voice'])
        self.assertIn('Lục:', cp['text'])
        self.assertNotIn('Tám Cân:', cp['text'])
        self.assertIn('Đi cẩn thận nhé Mận.', cp['text'])
        self.assertIn('1. Scene Context:', cp['text'])
        self.assertIn('7. Voice & Sound Direction:', cp['text'])
        self.assertIn('9. Negative Constraints:', cp['text'])
        self.assertIn('10. Technical Specifications:', cp['text'])
        self.assertEqual(cp['audit']['sections_found'], 10)
        self.assertTrue(cp['audit']['passed'])

        # State exposes live Quality Audit metadata for every scene card
        st_before = self.backend.get_state()['t2v']
        self.assertIn('audit', st_before['scenes'][0])
        self.assertFalse(st_before['scenes'][0]['audit']['passed'])  # raw 1-line prompt not yet 10 sections

        # Enhance endpoint upgrades scene asynchronously to full 10-section prompt -> passes audit!
        _, sample_scenes = t2v.parse_prompt_txt(t2v.SAMPLE_PROMPT_TEMPLATE, default_duration=10)
        upgraded = [t2v.SceneCard(
            title='SCENE 1: Đồi đêm nâng cấp',
            prompt=sample_scenes[0].prompt,
            narration=sample_scenes[0].narration,
            voice_direction='Thuyết minh ngoài khung hình · SFX: lá cây',
            duration=10,
        )]
        with mock.patch('webui.enhance_scenes_with_director_ai', return_value=('Lục: updated', upgraded)):
            status, _, raw = self._req('/api/t2v/enhance', method='POST', body={'indices': [0]})
            self.assertEqual(status, 200)
            self.assertTrue(json.loads(raw)['started'])
            if self.backend.t2v_worker:
                self.backend.t2v_worker.join(timeout=3.0)
        st = self.backend.get_state()['t2v']
        self.assertFalse(st['busy'])
        self.assertFalse(st['failed'])
        self.assertEqual(st['scenes'][0]['voice_direction'], 'Thuyết minh ngoài khung hình · SFX: lá cây')
        self.assertTrue(st['scenes'][0]['audit']['passed'])
        self.assertEqual(st['scenes'][0]['audit']['sections_found'], 10)


if __name__ == '__main__':
    unittest.main()



