import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import base64
import local_backend
from editor import Editor
from production import run_ffmpeg

class LocalBackendTests(unittest.TestCase):
    def setUp(self):
        self.settings_temp=tempfile.TemporaryDirectory()
        self.config_patch=patch('local_backend.CONFIG',Path(self.settings_temp.name)/'settings.json');self.config_patch.start()
    def tearDown(self):
        self.config_patch.stop();self.settings_temp.cleanup()
    def test_cloud_and_redirect_urls_rejected(self):
        for url in ['https://api.x.ai','http://example.com','http://user:pass@localhost:9000','http://127.0.0.1:9?redirect=x']:
            with patch.dict(os.environ,{'LOCAL_MODEL_URL':url}):
                with self.assertRaises(ValueError):local_backend.endpoint()
    def test_missing_local_configuration_is_clear(self):
        with tempfile.TemporaryDirectory() as folder,patch('local_backend.CONFIG',Path(folder)/'config.json'),patch.dict(os.environ,{'LOCAL_MODEL_URL':''}),patch('managed_models.motion_installed',return_value=False):
            state=local_backend.status();self.assertFalse(state['ready']);self.assertTrue(state['builtin']);self.assertIn('Automatic local model setup',state['message'])
    def test_dashboard_settings_persist_without_env_edit(self):
        with tempfile.TemporaryDirectory() as folder,patch('local_backend.CONFIG',Path(folder)/'config.json'),patch('local_backend.call',return_value={'ready':True,'models':{'video':'my-model'}}):
            result=local_backend.configure({'url':'http://127.0.0.1:9099'})
            self.assertTrue(result['ready']);self.assertEqual(local_backend.endpoint(),'http://127.0.0.1:9099')
            with self.assertRaises(ValueError):local_backend.configure({'url':'http://127.0.0.1:8000'})
    def test_completed_local_video_does_not_reserve_paid_budget(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);run_ffmpeg(['-f','lavfi','-i','color=blue:s=64x64:d=0.2','-c:v','libx264','sample.mp4'],root)
            editor=Editor(root/'editor');p=editor.create({'title':'Local test'})
            with patch('local_backend.configured_url',return_value='http://127.0.0.1:9099'),patch('local_backend.call',return_value={'video_base64':base64.b64encode((root/'sample.mp4').read_bytes()).decode()}),patch('telemetry.reserve',side_effect=AssertionError('No paid credit calculation')):
                local_backend.generate(editor,p,{'brief':'Local story','duration':15})
            saved=editor.read(p['id']);self.assertEqual(saved['status'],'ready');self.assertEqual(len(saved['exports']),1)

if __name__=='__main__':unittest.main()
