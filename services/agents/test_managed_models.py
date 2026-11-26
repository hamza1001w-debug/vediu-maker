import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import managed_models

class ManagedModelsTests(unittest.TestCase):
    def test_readiness_requires_both_real_models(self):
        with patch('managed_models.installed',return_value=True),patch('managed_models.motion_installed',return_value=False):
            s=managed_models.status();self.assertFalse(s['ready']);self.assertTrue(s['script_ready'])
        with patch('managed_models.installed',return_value=True),patch('managed_models.motion_installed',return_value=True):self.assertTrue(managed_models.status()['ready'])
    def test_incomplete_download_is_not_installed(self):
        with tempfile.TemporaryDirectory() as folder,patch('managed_models.MODEL',Path(folder)):
            (Path(folder)/'model.safetensors').write_bytes(b'partial')
            self.assertFalse(managed_models.installed())
    def test_urdu_voice_and_long_duration_block_before_inference(self):
        with patch('managed_models.motion_installed',return_value=True):
            with self.assertRaisesRegex(ValueError,'15 seconds'):managed_models.video(None,{}, {'duration':30})
            with self.assertRaisesRegex(ValueError,'English'):managed_models.video(None,{}, {'duration':15,'language':'ur','voice':True})
    def test_motion_requires_completed_inference_validation(self):
        with tempfile.TemporaryDirectory() as folder,patch('managed_models.ROOT',Path(folder)):
            marker=Path(folder)/'data/models/animatediff-lightning/installed.json';marker.parent.mkdir(parents=True);marker.write_text('{}')
            weights=Path(folder)/'data/models/sd15/unet/diffusion_pytorch_model.fp16.safetensors';weights.parent.mkdir(parents=True);weights.write_bytes(b'test marker only')
            self.assertFalse(managed_models.motion_installed())
            marker.write_text(json.dumps({'inference_verified':True}))
            self.assertTrue(managed_models.motion_installed())
    def test_cpu_script_has_no_cloud_fallback(self):
        with patch('managed_models.installed',return_value=False),patch('production.request',side_effect=AssertionError('No API')):
            with self.assertRaises(ValueError):managed_models.script({'brief':'Write story'})

if __name__=='__main__':unittest.main()
