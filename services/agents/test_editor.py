import base64
import json
import tempfile
import unittest
import uuid
import zipfile
from pathlib import Path
from unittest.mock import patch
from editor import Editor
from production import ffmpeg, run_ffmpeg, media_duration

class EditorTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.editor=Editor(self.root/'edits');self.p=self.editor.create({'title':'Original test'})
    def tearDown(self):self.temp.cleanup()
    def image(self):
        run_ffmpeg(['-f','lavfi','-i','color=c=red:s=128x128','-frames:v','1','test.png'],self.root)
        raw=(self.root/'test.png').read_bytes()
        p=self.editor.upload(self.p['id'],{'upload_id':uuid.uuid4().hex,'name':'face.png','offset':0,'chunk':base64.b64encode(raw).decode(),'final':True});self.p=p;return p['assets'][0]
    def test_paths_and_numbers_are_validated(self):
        with self.assertRaises(ValueError):self.editor.read('../escape')
        with self.assertRaises(ValueError):self.editor.update(self.p['id'],{'clips':[{'asset_id':'missing'}]})
        with self.assertRaises(ValueError):self.editor.upload(self.p['id'],{'upload_id':uuid.uuid4().hex,'name':'test.exe'})
    def test_chunk_offsets_prevent_corrupt_retries(self):
        body={'upload_id':uuid.uuid4().hex,'name':'test.png','offset':0,'chunk':base64.b64encode(b'first').decode()}
        self.editor.upload(self.p['id'],body)
        with self.assertRaises(ValueError):self.editor.upload(self.p['id'],body)
    def test_dataset_requires_rights_and_caption(self):
        a=self.image();self.p=self.editor.update(self.p['id'],{'references':[a['id']]})
        with self.assertRaises(ValueError):self.editor.dataset(self.p['id'],{})
        with self.assertRaises(ValueError):self.editor.dataset(self.p['id'],{'rights_confirmed':True})
        self.editor.update(self.p['id'],{'references':[a['id']],'captions':{a['id']:'Original fictional character, red background'}})
        result=self.editor.dataset(self.p['id'],{'rights_confirmed':True})
        with zipfile.ZipFile(self.editor.directory(self.p['id'])/result['url'].rsplit('/',1)[1]) as z:
            row=json.loads(z.read('metadata.jsonl'));self.assertEqual(row['sha256'],a['sha256']);self.assertIn(row['file_name'],z.namelist())
    def test_real_local_export_with_music_preserves_originals(self):
        a=self.image();d=self.editor.directory(self.p['id']);original=(d/a['file']).read_bytes()
        run_ffmpeg(['-f','lavfi','-i','sine=frequency=440:duration=1','song.wav'],self.root)
        raw=(self.root/'song.wav').read_bytes()
        p=self.editor.upload(self.p['id'],{'upload_id':uuid.uuid4().hex,'name':'song.wav','offset':0,'chunk':base64.b64encode(raw).decode(),'final':True})
        p=self.editor.update(p['id'],{'clips':[{'asset_id':a['id'],'duration':.5,'fit':'contain'},{'asset_id':a['id'],'duration':.5}],'music':{'asset_id':p['assets'][1]['id'],'volume':.2,'start':.1,'offset':0}})
        with patch('production.request',side_effect=AssertionError('No cloud calls')):self.editor.render(p)
        saved=self.editor.read(p['id']);output=d/saved['exports'][0]['file']
        self.assertAlmostEqual(media_duration(output),1,delta=.1);self.assertEqual((d/a['file']).read_bytes(),original)
        self.assertEqual(saved['status'],'ready')
    def test_missing_local_model_does_not_fallback(self):
        with self.assertRaises(ValueError):self.editor.launch(self.p['id'],'generate',{'prompt':'anything'})
    def test_bad_clip_or_nan_is_rejected(self):
        a=self.image()
        with self.assertRaises(ValueError):self.editor.update(self.p['id'],{'clips':[{'asset_id':a['id'],'duration':float('nan')}]})
    def test_original_upload_cannot_be_overwritten(self):
        a=self.image()
        with self.assertRaises(ValueError):self.editor.upload(self.p['id'],{'upload_id':a['id'],'name':'face.png','chunk':''})
    def test_local_generation_queues_once_and_imports_result(self):
        a=self.image();p=self.editor.update(self.p['id'],{'workflow':{'6':{'class_type':'CLIPTextEncode','inputs':{'text':'old'}}},'bindings':[{'node':'6','input':'text','source':'prompt'}]})
        class Reply:
            def __enter__(self):return self
            def __exit__(self,*_):pass
            def read(self,n=-1):
                if getattr(self,'sent',False):return b''
                self.sent=True;return (self.source).read_bytes()
        reply=Reply();reply.source=self.editor.directory(p['id'])/a['file']
        calls=[]
        def comfy(path,body=None):
            calls.append((path,body))
            if path=='/object_info':return {'CLIPTextEncode':{}}
            if path=='/prompt':return {'prompt_id':'local-job-1'}
            return {'local-job-1':{'outputs':{'9':{'images':[{'filename':'out.png','type':'output'}]}}}}
        with patch.object(self.editor,'comfy',side_effect=comfy),patch('editor.urlopen',return_value=reply),patch('production.request',side_effect=AssertionError('No paid calls')):
            self.editor.generate(p,{'prompt':'New original character image'})
        result=self.editor.read(p['id']);self.assertEqual(len(result['assets']),2);self.assertEqual(result['status'],'ready')
        queued=[body for path,body in calls if path=='/prompt'];self.assertEqual(len(queued),1);self.assertEqual(queued[0]['prompt']['6']['inputs']['text'],'New original character image')

if __name__=='__main__':unittest.main()
