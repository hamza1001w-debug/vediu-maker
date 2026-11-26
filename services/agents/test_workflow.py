import base64
import json
import os
import tempfile
import threading
import unittest
import zipfile
import telemetry
from pathlib import Path
from unittest.mock import patch
from server import Studio, CHARACTER
from production import LiveStudio, generate_script, render, run_ffmpeg, ffmpeg, media_duration
from workflow import options_from_request


class WorkflowOptionsTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.studio=LiveStudio(Studio(Path(self.tmp.name)/'studio.sqlite3'),CHARACTER)
    def tearDown(self):self.tmp.cleanup()
    def video(self, **options):
        v={'id':'b'*32,'mode':'live','provider':'XAI','topic':'Hope','title':'Hope','duration':30,'status':'failed','options':options_from_request(options),'scenes':[{'id':1,'narration':'A new beginning','prompt':'Sunrise, fictional character','status':'pending','attempts':0}]}
        self.studio.persist(v,'setup')
        directory=self.studio.root/v['id'];directory.mkdir()
        return v,directory
    def test_options_are_validated_and_images_skip_unused_nodes(self):
        options=options_from_request({'output':'images','voice':True,'subtitles':True,'visual_mode':'generated_video'})
        self.assertFalse(options['voice']);self.assertFalse(options['subtitles'])
        self.assertEqual(options['visual_mode'],'animated_images')
        for body in [{'language':'fr'},{'voice':'false'},{'output':'unknown'}]:
            with self.assertRaises(ValueError):options_from_request(body)
    def test_new_jobs_default_to_motion_but_legacy_jobs_keep_image_mode(self):
        telemetry.configure(self.studio.store,{'daily_limit_usd':100,'monthly_limit_usd':1000,'per_run_limit_usd':20,'rates':{f'xAI:{m}':{'request_ceiling_usd':1} for m in telemetry.models().values() if m}})
        body={'topic':'A hopeful young man takes action','duration':30,'confirm_paid':True}
        quote=telemetry.quote(self.studio.store,body)
        with patch('production.preflight'),patch.object(self.studio.jobs,'put'):
            result=self.studio.create({**body,'quote_id':quote['id']})
        self.assertEqual(result['options']['visual_mode'],'generated_video')
        self.assertEqual(options_from_request({})['visual_mode'],'animated_images')
    def test_motion_mode_submits_video_not_images(self):
        v,directory=self.video(visual_mode='generated_video',voice=False,subtitles=False)
        calls=[]
        def provider(url,body=None,key=None,**kwargs):
            calls.append(url)
            if url.endswith('/videos/generations'):
                self.assertIn('Continuous photorealistic live-action movement',body['prompt'])
                self.assertEqual(body['duration'],15)
                return {'request_id':'saved-motion-request'}
            if '/videos/' in url:return {'status':'done','video':{'url':'https://vidgen.x.ai/test.mp4'}}
            return b'clip-fixture'
        with patch.dict(os.environ,{'XAI_API_KEY':'test-key'},clear=True),patch('production.request',side_effect=provider),patch('production.render',return_value={'duration':30,'bytes':100}) as editor:
            self.studio.produce(v['id'])
            self.assertTrue(editor.call_args.kwargs['prefer_video'])
        self.assertTrue(calls[0].endswith('/videos/generations'))
        self.assertFalse(any('/images/' in url for url in calls))
        self.assertEqual(self.studio.get(v['id'])['scenes'][0]['video_request_id'],'saved-motion-request')
    def test_image_only_downloads_have_no_voice_or_render_calls(self):
        v,directory=self.video(output='images',language='en')
        (directory/'scene-1.jpg').write_bytes(b'\xff\xd8\xfffixture')
        with patch('production.request') as api,patch('production.render') as editor:
            self.studio.produce(v['id']);api.assert_not_called();editor.assert_not_called()
        result=self.studio.get(v['id'])
        self.assertEqual(result['status'],'images_ready')
        self.assertEqual(result['nodes']['voice']['status'],'skipped')
        with zipfile.ZipFile(directory/'images.zip') as archive:self.assertEqual(archive.namelist(),['scene-1.jpg'])
    def test_voice_and_visual_requests_actually_overlap(self):
        v,directory=self.video(language='en',subtitles=False)
        barrier=threading.Barrier(2)
        threads=set();lock=threading.Lock()
        def provider(url,body=None,key=None,**kwargs):
            with lock:threads.add(threading.get_ident())
            barrier.wait(timeout=3)
            if url.endswith('/tts'):
                self.assertEqual(body['language'],'en');return b'test-audio'
            return {'data':[{'b64_json':base64.b64encode(b'\xff\xd8\xfffixture').decode()}]}
        with patch.dict(os.environ,{'XAI_API_KEY':'test-key'},clear=True),patch('production.request',side_effect=provider),patch('production.render',return_value={'duration':30,'bytes':100}) as editor:
            self.studio.produce(v['id'])
            self.assertFalse(editor.call_args.kwargs['subtitles'])
        self.assertEqual(len(threads),2)
        result=self.studio.get(v['id'])
        self.assertEqual(result['nodes']['visual-1']['status'],'complete')
        self.assertEqual(result['nodes']['voice-1']['status'],'complete')
    def test_video_resume_polls_existing_request_without_buying_another(self):
        v,directory=self.video(visual_mode='generated_video',voice=False,subtitles=False)
        v['scenes'][0]['video_request_id']='known-request'
        self.studio.persist(v,'setup')
        calls=[]
        def provider(url,body=None,**kwargs):
            calls.append((url,body))
            if '/videos/' in url:return {'status':'done','video':{'url':'https://vidgen.x.ai/test.mp4'}}
            return b'media-fixture'
        with patch.dict(os.environ,{'XAI_API_KEY':'test-key'},clear=True),patch('production.request',side_effect=provider),patch('production.render',return_value={'duration':30,'bytes':100}):
            self.studio.produce(v['id'])
        self.assertEqual(len(calls),2)
        self.assertTrue(all(body is None for _,body in calls))
        self.assertTrue((directory/'scene-1.mp4').exists())
    def test_translation_changes_narration_before_voice_and_is_cached(self):
        v,directory=self.video(language='ur',translate=True,voice=False,subtitles=False)
        (directory/'scene-1.jpg').write_bytes(b'\xff\xd8\xfffixture')
        plan={'title':'امید','scenes':[{'narration':'ایک نئی امید','prompt':'Sunrise'}]}
        response={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(plan)}}]}
        with patch.dict(os.environ,{'XAI_API_KEY':'test-key'},clear=True),patch('production.request',return_value=response) as api,patch('production.render',return_value={'duration':30,'bytes':100}):
            self.studio.produce(v['id'])
            self.assertEqual(api.call_count,1)
            self.studio.produce(v['id'])
            self.assertEqual(api.call_count,1)
        result=self.studio.get(v['id'])
        self.assertEqual(result['scenes'][0]['narration'],'ایک نئی امید')
        self.assertEqual(result['nodes']['translation']['status'],'complete')
    def test_english_script_does_not_require_urdu_characters(self):
        plan={'title':'Hope','scenes':[{'narration':'Never give up.','prompt':'Sunrise'} for _ in range(3)]}
        response={'choices':[{'finish_reason':'stop','message':{'content':json.dumps(plan)}}]}
        with patch.dict(os.environ,{'XAI_API_KEY':'test-key'},clear=True),patch('production.request',return_value=response):
            self.assertEqual(generate_script('Hope',30,'fictional','en')['title'],'Hope')


@unittest.skipUnless(ffmpeg(),'FFmpeg required')
class SilentRenderTests(unittest.TestCase):
    def test_silent_video_without_subtitles_needs_no_audio_files(self):
        with tempfile.TemporaryDirectory() as temp:
            directory=Path(temp)
            run_ffmpeg(['-f','lavfi','-i','color=c=navy:s=180x320','-frames:v','1','scene-1.png'],directory)
            result=render(directory,[{'id':1,'narration':'Hope'}],15,voice=False,subtitles=False)
            self.assertFalse(result['voice']);self.assertFalse(result['subtitles'])
            self.assertFalse((directory/'captions.srt').exists())
            self.assertAlmostEqual(media_duration(directory/'final.mp4'),15,delta=.3)


if __name__=='__main__':unittest.main()
