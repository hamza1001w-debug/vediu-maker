import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.request import urlopen
from http.server import ThreadingHTTPServer
from server import Studio, Handler, CHARACTER
from production import LiveStudio, request
from workflow import options_from_request
import telemetry

class TelemetryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.store=Studio(Path(self.tmp.name)/'studio.sqlite3')
        self.studio=LiveStudio(self.store,CHARACTER)
        self.body={'topic':'A hopeful story','duration':30,'visual_mode':'animated_images','voice':False,'subtitles':False,'scene_count':1,'confirm_paid':True}
        self.config={'daily_limit_usd':100,'monthly_limit_usd':1000,'per_run_limit_usd':20,'rates':{f'xAI:{m}':{'request_ceiling_usd':1} for m in telemetry.models().values() if m}}
        telemetry.configure(self.store,self.config)
    def tearDown(self):self.tmp.cleanup()
    def create(self):
        quote=telemetry.quote(self.store,self.body)
        with patch('production.preflight'),patch.object(self.studio.jobs,'put'):
            return self.studio.create({**self.body,'quote_id':quote['id']})
    def test_missing_configuration_is_not_a_free_estimate(self):
        telemetry.configure(self.store,{})
        q=telemetry.quote(self.store,self.body)
        self.assertIsNone(q['estimated_usd']);self.assertFalse(q['approvable'])
        with patch('production.preflight'):
            with self.assertRaises(ValueError):self.studio.create({**self.body,'quote_id':q['id']})
        self.assertEqual(self.studio.all(),[])
    def test_saved_run_allowance_unblocks_empty_rates_only_when_explicit(self):
        limits={'daily_limit_usd':.41,'monthly_limit_usd':.41,'per_run_limit_usd':.41,'rates':{}}
        telemetry.configure(self.store,limits)
        self.assertFalse(telemetry.quote(self.store,self.body)['approvable'])
        self.body.update(duration=15,budget_mode='allowance')
        quote=telemetry.quote(self.store,self.body)
        self.assertTrue(quote['approvable'])
        self.assertLessEqual(quote['estimated_usd'],.41)
        self.assertIn('not provider price estimates',quote['allocation_note'])
        with patch('production.preflight'),patch.object(self.studio.jobs,'put'):
            v=self.studio.create({**self.body,'quote_id':quote['id']})
        self.assertEqual(v['duration'],15)
        self.assertEqual(telemetry.settings(self.store),limits)
        for row in quote['rows']:
            node='visual-1' if row['node']=='visuals' else row['node']
            telemetry.reserve(self.studio,v,node,row['provider'],row['model'],'image' if row['node']=='visuals' else 'text')
        with self.assertRaises(telemetry.WorkflowPaused):
            telemetry.reserve(self.studio,v,'script','xAI',telemetry.models()['script_xai'],'text')
    def test_allowance_mode_still_requires_saved_limits(self):
        telemetry.configure(self.store,{})
        q=telemetry.quote(self.store,{**self.body,'duration':15,'budget_mode':'allowance'})
        self.assertFalse(q['approvable'])
    def test_detailed_brief_survives_quote_and_creation_without_truncation(self):
        brief='Describe the character, story, camera movement, lighting and scene continuity. '*100
        self.body['topic']=brief
        video=self.create()
        self.assertGreater(len(video['topic']),160)
        self.assertEqual(video['topic'],brief.strip())
    def test_quote_is_single_use_and_bound_to_options(self):
        q=telemetry.quote(self.store,self.body)
        with self.store.db() as db:
            with self.assertRaisesRegex(ValueError,'match'):telemetry.consume_quote(self.store,db,{**self.body,'duration':45,'quote_id':q['id']})
        with self.store.db() as db:telemetry.consume_quote(self.store,db,{**self.body,'quote_id':q['id']})
        with self.store.db() as db:
            with self.assertRaisesRegex(ValueError,'already used'):telemetry.consume_quote(self.store,db,{**self.body,'quote_id':q['id']})
    def test_no_approval_cannot_start_and_expired_quotes_fail(self):
        q=telemetry.quote(self.store,self.body)
        with self.store.db() as db:
            with self.assertRaisesRegex(ValueError,'Approve'):telemetry.consume_quote(self.store,db,{**self.body,'quote_id':q['id'],'confirm_paid':False})
            db.execute('UPDATE quotes SET expires=0')
        with self.store.db() as db:
            with self.assertRaisesRegex(ValueError,'expired'):telemetry.consume_quote(self.store,db,{**self.body,'quote_id':q['id']})
    def test_concurrent_requests_cannot_over_reserve(self):
        v=self.create();v['budget_approval']['estimated_usd']=1.5;self.studio.persist(v,'test')
        successes=[];failures=[]
        def task():
            try:successes.append(telemetry.reserve(self.studio,v,'script','xAI',telemetry.models()['script_xai'],'text'))
            except telemetry.WorkflowPaused:failures.append(True)
        threads=[threading.Thread(target=task) for _ in range(2)]
        for t in threads:t.start()
        for t in threads:t.join()
        self.assertEqual(len(successes),1);self.assertEqual(len(failures),1)
    def test_actual_ticks_and_unknown_binary_usage_are_distinct(self):
        v=self.create()
        uid=telemetry.reserve(self.studio,v,'script','xAI',telemetry.models()['script_xai'],'text')
        telemetry.settle(self.store,uid,{'usage':{'cost_in_usd_ticks':400000000,'prompt_tokens':15,'completion_tokens':20},'id':'real-id'})
        telemetry.settle(self.store,uid,{'usage':{'cost_in_usd_ticks':400000000}})
        unknown=telemetry.reserve(self.studio,v,'visual-1','xAI',telemetry.models()['visual_image'],'image')
        telemetry.settle(self.store,unknown,error=True)
        result=telemetry.dashboard(self.store)
        self.assertAlmostEqual(result['month']['actual_usd'],.04)
        self.assertAlmostEqual(result['month']['committed_usd'],1.04)
        self.assertEqual(result['month']['unreported_requests'],1)
        self.assertTrue(all(v is None for v in result['provider_balances'].values()))
        reported=next(row for row in result['records'] if row['id']==uid)
        self.assertEqual(reported['input_tokens'],15);self.assertEqual(reported['request_id'],'real-id')
    def test_application_limits_prevent_submission(self):
        v=self.create()
        telemetry.configure(self.store,{**self.config,'daily_limit_usd':.5})
        with self.assertRaisesRegex(telemetry.WorkflowPaused,'spending limit'):telemetry.reserve(self.studio,v,'script','xAI',telemetry.models()['script_xai'],'text')
        self.assertEqual(telemetry.dashboard(self.store)['records'],[])
    def test_reported_overage_pauses_even_after_last_request(self):
        v=self.create()
        uid=telemetry.reserve(self.studio,v,'script','xAI',telemetry.models()['script_xai'],'text')
        telemetry.settle(self.store,uid,{'usage':{'cost_in_usd_ticks':30000000000}})
        with self.assertRaisesRegex(telemetry.WorkflowPaused,'exceeded'):telemetry.checkpoint_control(self.studio,v)
    def test_quality_specific_ceiling_and_model_allowlist(self):
        model=telemetry.models()['visual_image']
        config={**self.config,'rates':{**self.config['rates'],f'xAI:{model}:high':{'request_ceiling_usd':2}}}
        telemetry.configure(self.store,config)
        q=telemetry.quote(self.store,{**self.body,'quality':'high'})
        self.assertEqual(next(row for row in q['rows'] if row['node']=='visuals')['estimate_usd'],2)
        with self.assertRaisesRegex(ValueError,'backend-allowed'):telemetry.quote(self.store,{**self.body,'script_model':'arbitrary-model'})
    def test_settings_changes_invalidate_unconsumed_quotes(self):
        q=telemetry.quote(self.store,self.body)
        telemetry.configure(self.store,{**self.config,'daily_limit_usd':200})
        with self.store.db() as db:
            with self.assertRaises(ValueError):telemetry.consume_quote(self.store,db,{**self.body,'quote_id':q['id']})
    def test_local_regeneration_cannot_hide_missing_billable_sources(self):
        v=self.create();v['status']='failed';v['scenes']=[{'id':1,'status':'pending','narration':'Hello','prompt':'Sunrise'}]
        self.studio.persist(v,'failed')
        with self.assertRaisesRegex(ValueError,'source assets'):self.studio.action(v['id'],'regenerate_estimate',{'node':'render'})
        q=self.studio.action(v['id'],'regenerate_estimate',{'node':'visuals','scenes':[1]})
        self.assertEqual(q['rows'][0]['requests'],1)
    def test_model_selection_is_frozen_in_approved_production(self):
        v=self.create()
        self.assertEqual(v['options']['script_model'],telemetry.models()['script_xai'])
        self.assertEqual(v['options']['visual_model'],telemetry.models()['visual_image'])
    def test_real_request_boundary_tracks_without_leaking_keys(self):
        v=self.create()
        class Response:
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def read(self,n):return json.dumps({'usage':{'cost_in_usd_ticks':100000000,'input_tokens':2,'output_tokens':3}}).encode()
        with patch('production.urlopen',return_value=Response()),telemetry.context(self.studio,v,'script'):
            request('https://api.x.ai/v1/chat/completions',{'model':telemetry.models()['script_xai']},'private-test-key')
        rows=telemetry.dashboard(self.store)['records']
        self.assertEqual(rows[0]['actual'],.01)
        self.assertNotIn('private-test-key',json.dumps(rows))
    def test_pause_cannot_be_overwritten_by_inflight_worker(self):
        v=self.create();v['status']='generating';self.studio.persist(v,'generating')
        self.studio.action(v['id'],'pause',{})
        v['status']='generating';v['nodes']={'visuals':{'status':'complete'}}
        self.studio.persist(v,'late_worker_result')
        self.assertEqual(self.studio.get(v['id'])['status'],'paused')
        with self.assertRaises(telemetry.WorkflowPaused):telemetry.reserve(self.studio,v,'script','xAI',telemetry.models()['script_xai'],'text')
    def test_history_records_real_timestamps_and_redacts_credentials(self):
        v=self.create()
        with patch.dict(os.environ,{'XAI_API_KEY':'secret-credential-value'}):
            v['nodes']={'script':{'status':'running','input':{'topic':v['topic']}}};self.studio.persist(v,'script_running')
            v['nodes']['script'].update(status='failed',error='Bearer secret-credential-value');self.studio.persist(v,'script_failed')
        history=telemetry.history(self.store,v['id'])
        self.assertTrue(any(row['node']=='script' and row['data'].get('started_at') for row in history))
        self.assertNotIn('secret-credential-value',json.dumps(history))
    def test_selected_regeneration_keeps_original_assets_and_usage(self):
        v=self.create();v.update(status='review',scenes=[{'id':1,'status':'complete','narration':'Hello','prompt':'A sunrise'}],render={'mp4':'old'},approved_at='previous',approved_sha256='old')
        self.studio.persist(v,'finished')
        directory=self.studio.root/v['id'];directory.mkdir(exist_ok=True)
        (directory/'scene-1.jpg').write_bytes(b'original-visual');(directory/'voice-1.mp3').write_bytes(b'original-voice');(directory/'final.mp4').write_bytes(b'original-final')
        q=self.studio.action(v['id'],'regenerate_estimate',{'node':'visuals','scenes':[1]})
        self.assertEqual(q['estimated_usd'],1)
        with patch.object(self.studio.jobs,'put'):
            revision=self.studio.action(v['id'],'regenerate',{'node':'visuals','scenes':[1],'quote_id':q['id'],'confirm_paid':True})
        self.assertEqual((directory/'scene-1.jpg').read_bytes(),b'original-visual')
        self.assertTrue((self.studio.root/revision['id']/'voice-1.mp3').is_file())
        self.assertFalse((self.studio.root/revision['id']/'scene-1.jpg').exists())
        self.assertNotIn('approved_sha256',revision);self.assertIsNone(revision['render']);self.assertEqual(revision['parent_id'],v['id'])
    def test_final_decisions_retain_history_and_block_schedule(self):
        v=self.create();v['status']='review';self.studio.persist(v,'finished')
        draft=self.studio.action(v['id'],'draft',{'note':'Keep this version'})
        self.assertEqual(draft['status'],'draft')
        rejected=self.studio.action(v['id'],'reject',{})
        self.assertEqual(rejected['status'],'rejected')
        with self.assertRaises(ValueError):self.studio.action(v['id'],'schedule',{})
        self.assertTrue(any(e['kind']=='reject' for e in telemetry.history(self.store,v['id'])))
    def test_restart_preserves_reserved_usage_and_requires_explicit_resume(self):
        v=self.create();telemetry.reserve(self.studio,v,'script','xAI',telemetry.models()['script_xai'],'text')
        restarted=LiveStudio(self.store,CHARACTER)
        self.assertEqual(restarted.get(v['id'])['status'],'interrupted')
        self.assertEqual(telemetry.dashboard(self.store)['month']['committed_usd'],1)
    def test_sse_sends_real_snapshot_with_cursor(self):
        self.create()
        handler=type('TestHandler',(Handler,),{'studio':self.studio})
        server=ThreadingHTTPServer(('127.0.0.1',0),handler)
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            with urlopen(f'http://127.0.0.1:{server.server_port}/events',timeout=3) as response:
                self.assertEqual(response.headers['Content-Type'],'text/event-stream')
                self.assertTrue(response.readline().startswith(b'id: '))
                self.assertEqual(response.readline(),b'event: studio\n')
                snapshot=json.loads(response.readline().decode()[6:])
                self.assertEqual(snapshot['videos'][0]['topic'],self.body['topic'])
                self.assertIn('billing',snapshot)
        finally:server.shutdown();server.server_close();thread.join()

if __name__=='__main__':unittest.main()
