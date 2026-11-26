import hashlib
import base64
import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from http.server import ThreadingHTTPServer
from server import Studio, Handler, CHARACTER
from production import LiveStudio, render, ffmpeg, run_ffmpeg, media_duration, preflight, capabilities, generate_script, render_timing


class ProductionTests(unittest.TestCase):
    def test_short_narration_extends_visuals_without_slowing_speech(self):
        target,speed,lengths=render_timing([7.1,7.4,6.8],30)
        self.assertEqual(target,30)
        self.assertEqual(speed,1)
        self.assertAlmostEqual(sum(lengths),30)
    def test_fifteen_second_timing_is_supported(self):
        target,speed,lengths=render_timing([4,4,4],15)
        self.assertEqual(target,15)
        self.assertEqual(speed,1)
        self.assertEqual(lengths,[5,5,5])
    def test_requested_duration_is_used_for_visual_holds(self):
        target,speed,lengths=render_timing([10,10,10],45)
        self.assertEqual(lengths,[15,15,15])
        self.assertEqual(speed,1)
    def test_saved_asset_render_never_calls_provider(self):
        v=self.video('failed')
        v['scenes']=[{'id':1,'narration':'Hope','prompt':'Sunrise','status':'complete'}]
        self.studio.persist(v,'setup')
        directory=self.studio.root/v['id']
        (directory/'scene-1.jpg').write_bytes(b'cached image')
        (directory/'voice-1.mp3').write_bytes(b'cached voice')
        with patch('production.request',side_effect=AssertionError('Paid API must never be called')),patch('production.render',return_value={'duration':30,'bytes':100}):
            self.studio.render_saved(v['id'])
        self.assertEqual(self.studio.get(v['id'])['status'],'review')
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Studio(Path(self.tmp.name) / 'studio.sqlite3')
        self.studio = LiveStudio(self.store, CHARACTER)
    def tearDown(self): self.tmp.cleanup()
    def video(self, status='review'):
        v = {'id': 'a'*32, 'title': 'Test story', 'topic':'A meaningful topic', 'mode':'live', 'duration':45, 'status':status, 'scenes':[], 'render':{'mp4':'test'}, 'schedule':None}
        self.studio.persist(v, 'test_setup')
        directory = self.studio.root / v['id']
        directory.mkdir(exist_ok=True)
        (directory / 'final.mp4').write_bytes(b'actual media fixture bytes')
        return v
    def test_missing_keys_never_create_fake_job(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, 'Connect production'): self.studio.create({'topic':'test'})
        self.assertEqual(self.studio.all(), [])
    def test_xai_preflight_does_not_need_openai(self):
        with patch.dict(os.environ, {'XAI_API_KEY':'test-key'}, clear=True), patch('production.ffmpeg',return_value='test-ffmpeg'):
            preflight()
            self.assertIn('xAI',[p['name'] for p in capabilities()])
    def test_one_active_production_prevents_duplicate_paid_runs(self):
        self.video('generating')
        with patch('production.preflight'):
            with self.assertRaisesRegex(ValueError,'already active'):
                self.studio.create({'topic':'A new hopeful story','duration':30,'provider':'XAI','confirm_paid':True})
        self.assertEqual(len(self.studio.all()),1)
    def test_script_uses_xai_schema_and_key_only(self):
        plan={'title':'امید','scenes':[{'narration':'ایک نئی امید','prompt':'Original fictional man at sunrise'} for _ in range(3)]}
        response={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(plan)}}]}
        with patch.dict(os.environ,{'XAI_API_KEY':'xai-test'},clear=True),patch('production.request',return_value=response) as upstream:
            self.assertEqual(len(generate_script('hope',30,'fictional character')['scenes']),3)
            self.assertEqual(upstream.call_args.args[0],'https://api.x.ai/v1/chat/completions')
            self.assertEqual(upstream.call_args.args[2],'xai-test')
            self.assertLessEqual(upstream.call_args.args[1]['max_tokens'],6000)
    def test_optional_openai_script_tracks_compatible_schema_without_model_substitution(self):
        plan={'title':'Hope','scenes':[{'narration':'A new beginning','prompt':'Sunrise'}]}
        response={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(plan)}}]}
        with patch.dict(os.environ,{'OPENAI_API_KEY':'test-only','OPENAI_SCRIPT_MODEL':'account-selected-model'},clear=True),patch('production.request',return_value=response) as upstream:
            result=generate_script('hope',30,'fictional character','en','animated_images',1,'OpenAI')
            self.assertEqual(len(result['scenes']),1)
            self.assertEqual(upstream.call_args.args[0],'https://api.openai.com/v1/chat/completions')
            body=upstream.call_args.args[1]
            self.assertEqual(body['model'],'account-selected-model')
            self.assertLessEqual(body['max_completion_tokens'],6000)
            self.assertEqual(body['response_format']['json_schema']['schema']['properties']['scenes']['maxItems'],1)
    def test_voice_and_images_use_xai_without_openai_credentials(self):
        v=self.video('failed')
        v.update(provider='XAI',scenes=[{'id':1,'narration':'امید','prompt':'A hopeful fictional man','status':'pending','attempts':0}])
        self.studio.persist(v,'test_setup')
        jpg=b'\xff\xd8\xfffixture'
        def provider(url,body=None,key=None,**kwargs):
            self.assertTrue(url.startswith('https://api.x.ai/'))
            self.assertEqual(key,'xai-test')
            if url.endswith('/tts'):
                self.assertEqual(body['language'],'auto')
                return b'test-audio'
            self.assertEqual(body['n'],1)
            self.assertEqual(body['resolution'],'1k')
            return {'data':[{'b64_json':base64.b64encode(jpg).decode()}]}
        with patch.dict(os.environ,{'XAI_API_KEY':'xai-test'},clear=True),patch('production.request',side_effect=provider) as upstream,patch('production.render',return_value={'duration':30,'bytes':100}):
            self.studio.produce(v['id'])
            self.assertEqual(upstream.call_count,2)
        self.assertEqual((self.studio.root/v['id']/'scene-1.jpg').read_bytes(),jpg)
        self.assertEqual(self.studio.get(v['id'])['status'],'review')
    def test_image_checkpoint_is_reused_without_paid_requests(self):
        v=self.video('failed')
        v.update(provider='XAI',scenes=[{'id':1,'narration':'امید','prompt':'A hopeful fictional man','status':'pending','attempts':1}])
        self.studio.persist(v,'test_setup')
        directory=self.studio.root/v['id']
        (directory/'voice-1.mp3').write_bytes(b'cached audio')
        (directory/'scene-1.png').write_bytes(b'cached image')
        with patch('production.request') as upstream, patch('production.render',return_value={'duration':30,'bytes':100}) as editor:
            self.studio.produce(v['id'])
            upstream.assert_not_called()
            editor.assert_called_once()
        self.assertEqual(self.studio.get(v['id'])['status'],'review')
    def test_xai_image_is_decoded_and_checkpointed(self):
        v=self.video('failed')
        v.update(provider='XAI',scenes=[{'id':1,'narration':'امید','prompt':'A hopeful fictional man','status':'pending','attempts':0}])
        self.studio.persist(v,'test_setup')
        directory=self.studio.root/v['id']
        (directory/'voice-1.mp3').write_bytes(b'cached audio')
        png=b'\x89PNG\r\n\x1a\nfixture'
        with patch.dict(os.environ,{'XAI_API_KEY':'test-only'},clear=True), patch('production.request',return_value={'data':[{'b64_json':base64.b64encode(png).decode()}]}) as upstream, patch('production.render',return_value={'duration':30,'bytes':100}):
            self.studio.produce(v['id'])
            self.assertEqual(upstream.call_count,1)
            self.assertEqual(upstream.call_args.args[0],'https://api.x.ai/v1/images/generations')
        self.assertEqual((directory/'scene-1.png').read_bytes(),png)
        self.assertEqual(self.studio.get(v['id'])['scenes'][0]['image_submission'],'complete')
    def test_approval_requires_media(self):
        v = self.video('generating')
        with self.assertRaises(ValueError): self.studio.action(v['id'], 'approve', {})
        v['status']='review'; self.studio.persist(v, 'test')
        approved = self.studio.action(v['id'], 'approve', {'note':'Reviewed'})
        self.assertEqual(approved['approved_sha256'], hashlib.sha256(b'actual media fixture bytes').hexdigest())
    def test_schedule_requires_configured_platform(self):
        v = self.video()
        self.studio.action(v['id'], 'approve', {})
        with patch.dict(os.environ, {'N8N_PUBLISH_WEBHOOK':'http://n8n/webhook/test','AUTOMATION_TOKEN':'test-only','PUBLISH_PLATFORMS':'YouTube'}):
            at = (datetime.now(timezone.utc)+timedelta(hours=1)).isoformat()
            with self.assertRaises(ValueError): self.studio.action(v['id'],'schedule',{'at':at,'platforms':['TikTok']})
            scheduled=self.studio.action(v['id'],'schedule',{'at':at,'platforms':['YouTube']})
        self.assertEqual(scheduled['status'],'scheduled')
    def test_changed_media_cannot_publish(self):
        v=self.video()
        v=self.studio.action(v['id'],'approve',{})
        v.update(status='scheduled',schedule={'at':'2020-01-01T00:00:00+00:00','platforms':['YouTube']})
        self.studio.persist(v,'test')
        (self.studio.root/v['id']/'final.mp4').write_bytes(b'changed')
        with patch('production.request') as upstream:
            self.studio.tick()
            upstream.assert_not_called()
        self.assertEqual(self.studio.get(v['id'])['status'],'failed')
    def test_receipt_is_required_and_dispatch_runs_once(self):
        v=self.video()
        v=self.studio.action(v['id'],'approve',{})
        v.update(status='scheduled',schedule={'at':'2020-01-01T00:00:00+00:00','platforms':['YouTube']})
        self.studio.persist(v,'test')
        with patch.dict(os.environ, {'N8N_PUBLISH_WEBHOOK':'http://n8n/webhook/test','AUTOMATION_TOKEN':'test-only'}), patch('production.request',return_value={'message':'accepted'}) as upstream:
            self.studio.tick(); self.studio.tick()
            self.assertEqual(upstream.call_count,1)
        self.assertEqual(self.studio.get(v['id'])['status'],'dispatched')
        with self.assertRaises(ValueError): self.studio.action(v['id'],'receipt',{'platform':'YouTube','external_id':''})
        v=self.studio.action(v['id'],'receipt',{'platform':'YouTube','external_id':'actual-platform-id'})
        self.assertEqual(v['status'],'published')
    def test_http_range_and_callback_auth(self):
        v=self.video()
        handler=type('TestHandler',(Handler,),{'studio':self.studio})
        server=ThreadingHTTPServer(('127.0.0.1',0),handler)
        t=threading.Thread(target=server.serve_forever,daemon=True); t.start()
        base=f'http://127.0.0.1:{server.server_port}'
        try:
            with urlopen(Request(base+f'/media/{v["id"]}/final.mp4',headers={'Range':'bytes=0-5'})) as response:
                self.assertEqual(response.status,206)
                self.assertEqual(response.read(),b'actual')
            with self.assertRaises(HTTPError) as error:
                urlopen(Request(base+f'/videos/{v["id"]}/receipt',data=b'{}',headers={'Content-Type':'application/json'}))
            self.assertEqual(error.exception.code,401)
            error.exception.close()
        finally: server.shutdown();server.server_close();t.join()
    def test_training_export_contains_only_reviewed_live_data(self):
        self.video()
        self.assertEqual(self.studio.export()['count'],0)
        self.studio.action('a'*32,'approve',{})
        result=self.studio.export()
        self.assertEqual(result['count'],1)
        self.assertNotIn('mock_fixture',Path(result['path']).read_text(encoding='utf-8'))


@unittest.skipUnless(ffmpeg(), 'Install requirements.txt to run the real render integration test')
class RenderIntegrationTests(unittest.TestCase):
    def test_animated_image_renders_real_mp4(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp)
            run_ffmpeg(['-f','lavfi','-i','testsrc2=s=180x320','-frames:v','1','scene-1.png'],directory)
            run_ffmpeg(['-f','lavfi','-i','sine=frequency=440:duration=21.3','-c:a','libmp3lame','voice-1.mp3'],directory)
            result=render(directory,[{'id':1,'narration':'ہر نئی صبح ایک نئی امید لے کر آتی ہے'}],30)
            self.assertEqual(result['visual_format'],'animated_images')
            self.assertGreater(result['bytes'],10000)
            self.assertAlmostEqual(media_duration(directory/'final.mp4'),30,delta=.3)
            self.assertGreater(result['visual_hold_seconds'],8)
    def test_renders_playable_vertical_mp4_with_audio_and_urdu_captions(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp)
            # Synthetic sources exist exclusively inside the integration test.
            run_ffmpeg(['-f','lavfi','-i','color=c=0x142b45:s=180x320:r=30','-t','1','-an','-c:v','libx264','scene-1.mp4'],directory)
            run_ffmpeg(['-f','lavfi','-i','sine=frequency=440:duration=30','-c:a','libmp3lame','voice-1.mp3'],directory)
            result=render(directory,[{'id':1,'narration':'ہر نئی صبح ایک نئی امید اور ایک نیا موقع لے کر آتی ہے'}])
            self.assertGreater(result['bytes'],10000)
            self.assertAlmostEqual(media_duration(directory/'final.mp4'),30,delta=.3)
            self.assertIn('ہر نئی صبح',(directory/'captions.srt').read_text(encoding='utf-8'))

if __name__=='__main__':unittest.main()
