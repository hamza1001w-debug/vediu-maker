import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from creative import production_brief,enrich_scenes,review_story,visual_prompt,cpu_profile,asset_manifest
from production import generate_script


class CreativeTests(unittest.TestCase):
    def brief(self):return production_brief('Take the first step',30,{'scene_count':3,'language':'en','visual_mode':'generated_video'}, {'name':'Ayaan','description':'Original fictional Pakistani man in a navy kurta'})
    def scenes(self):return [{'id':i+1,'narration':'A new beginning','prompt':'A man walks outside into the morning light'} for i in range(3)]
    def test_plan_keeps_one_identity_and_measured_shot_budget(self):
        brief=self.brief();scenes=enrich_scenes(self.scenes(),brief)
        self.assertEqual(scenes[-1]['shot_plan']['planned_end'],30)
        self.assertTrue(all(s['shot_plan']['character_name']=='Ayaan' for s in scenes))
        self.assertEqual(brief['research'],'Local production planning only; no external fact research performed')
    def test_supplied_direction_is_preserved_and_gaps_are_filled(self):
        scenes=self.scenes();scenes[0]['direction']={'camera_movement':'Slow lateral track'}
        enrich_scenes(scenes,self.brief())
        self.assertEqual(scenes[0]['direction']['camera_movement'],'Slow lateral track')
        self.assertTrue(scenes[0]['direction']['lighting'])
    def test_pacing_warnings_do_not_discard_paid_material(self):
        brief=self.brief();scenes=enrich_scenes(self.scenes(),brief)
        report=review_story(scenes,brief)
        self.assertTrue(report['warnings'])
        self.assertTrue(report['checks']['scene_count_matches'])
    def test_visual_request_contains_shot_controls_not_random_camera_angles(self):
        brief=self.brief();scene=enrich_scenes(self.scenes(),brief)[0]
        prompt=visual_prompt(scene,brief,True)
        for value in ['Ayaan','Camera Movement:','Lighting:','Continuity:','safe crop','live-action movement']:
            self.assertIn(value,prompt)
    def test_cpu_worker_allocation_never_exceeds_detected_cores(self):
        with patch('creative.os.cpu_count',return_value=8),patch.dict(os.environ,{'LOCAL_RENDER_WORKERS':'20','FFMPEG_THREADS':'20'}):
            result=cpu_profile()
        self.assertLessEqual(result['render_workers']*result['threads_per_worker'],8)
        self.assertEqual(result['provider_workers'],2)
    def test_asset_fingerprints_preserve_provenance(self):
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp);(root/'scene-1.jpg').write_bytes(b'paid-image');(root/'voice-1.mp3').write_bytes(b'paid-audio');(root/'cut-1.mp4').write_bytes(b'derivative')
            manifest=asset_manifest(root)
            self.assertEqual(len(manifest),2)
            self.assertTrue(all(len(row['sha256'])==64 for row in manifest))
    def test_script_schema_requests_direction_without_unbounded_output(self):
        import json
        plan={'title':'Hope','scenes':self.scenes()}
        response={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(plan)}}]}
        with patch.dict(os.environ,{'XAI_API_KEY':'test-only'},clear=True),patch('production.request',return_value=response) as api:
            generate_script('Hope',30,'Ayaan: fictional man','en','generated_video')
        body=api.call_args.args[1]
        item=body['response_format']['json_schema']['schema']['properties']['scenes']['items']
        self.assertIn('direction',item['required'])
        self.assertLessEqual(body['max_tokens'],6000)
        self.assertIn('never invent a replacement name',body['messages'][0]['content'])
    def test_failed_delivery_qa_preserves_previous_final_video(self):
        from encoding import render_project
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/'scene-1.jpg').write_bytes(b'paid-source-image')
            (root/'final.mp4').write_bytes(b'previous-approved-final')
            def encode(args,directory):(Path(directory)/args[-1]).write_bytes(b'new-local-output')
            with patch.dict(os.environ,{'LOCAL_RENDER_WORKERS':'1','FFMPEG_THREADS':'1'}),patch('production.run_ffmpeg',side_effect=encode),patch('production.media_duration',return_value=30),patch('encoding.delivery_qa',side_effect=RuntimeError('Invalid delivery')):
                with self.assertRaises(RuntimeError):render_project(root,[{'id':1,'narration':'Hope'}],30,voice=False,subtitles=False)
            self.assertEqual((root/'final.mp4').read_bytes(),b'previous-approved-final')
            self.assertEqual((root/'scene-1.jpg').read_bytes(),b'paid-source-image')


if __name__=='__main__':unittest.main()
