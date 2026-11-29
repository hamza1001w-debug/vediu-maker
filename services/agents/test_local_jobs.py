import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from local_jobs import LocalJobs, pasted_scenes


class LocalJobTests(unittest.TestCase):
    def test_pasted_scene_directions_and_narration_stay_separate(self):
        text = '**[Scene 1 (4 seconds)]** *Visuals: A hiker walks.* *Narration:* "Keep going."'
        self.assertEqual(pasted_scenes(text), [{'prompt': 'A hiker walks.', 'narration': 'Keep going.'}])

    def test_paste_runs_motion_directly_and_records_live_node(self):
        with tempfile.TemporaryDirectory() as directory:
            jobs = LocalJobs(directory)
            working = threading.Event()
            release = threading.Event()
            finished = threading.Event()

            def video(store, job, body, mark):
                self.assertEqual(job['local_plan'][0]['prompt'], 'A forest path')
                mark('visuals', 'running', 'Generating scene 1 of 1')
                working.set()
                release.wait(5)
                job['status'] = 'ready'
                mark('visuals', 'complete', 'Scenes ready')
                mark('render', 'complete', 'Video ready')

            original_save = jobs.save

            def save(job):
                result = original_save(job)
                if job['nodes'].get('render', {}).get('status') == 'complete':
                    finished.set()
                return result

            with patch('local_backend.status', return_value={'builtin': True, 'motion_ready': True}), \
                 patch('managed_models.video', side_effect=video), \
                 patch('managed_models.script', side_effect=AssertionError('Pasted input must bypass scriptwriting')), \
                 patch.object(jobs, 'save', side_effect=save):
                job = jobs.launch({'kind': 'video', 'script': 'A forest path'})
                try:
                    self.assertTrue(working.wait(5))
                    live = jobs.listing()[0]
                    self.assertEqual(live['id'], job['id'])
                    self.assertEqual(live['nodes']['visuals']['status'], 'running')
                finally:
                    release.set()
                self.assertTrue(finished.wait(5))
                self.assertEqual(jobs.listing()[0]['status'], 'ready')

    def test_previous_exports_remain_in_library(self):
        with tempfile.TemporaryDirectory() as directory:
            jobs = LocalJobs(directory)
            pid = '1' * 32
            project = Path(directory) / 'editor' / pid / 'project.json'
            project.parent.mkdir(parents=True)
            project.write_text(json.dumps({'id': pid, 'title': 'Old export', 'status': 'ready',
                                           'exports': [{'file': '2' * 32 + '.mp4'}]}))
            self.assertEqual(jobs.listing()[0]['id'], pid)
