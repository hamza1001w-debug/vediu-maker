"""Persistent local generation jobs and read-only access to previous exports."""
import json
import re
import threading
import uuid
from pathlib import Path

import local_backend
import managed_models

LOCK = threading.RLock()
ACTIVE = set()


def pasted_scenes(text):
    """Use pasted directions and narration directly, without a script model."""
    try:
        raw = re.sub(r'^\s*```(?:json)?\s*|\s*```\s*$', '', text.strip())
        source = json.loads(raw)
    except ValueError:
        source = None
    if isinstance(source, dict) and isinstance(source.get('scenes'), list):
        scenes = source['scenes']
    else:
        blocks = re.split(
            r'(?im)\*{0,2}\[Scene\s+\d+[^\]\n]*\]\*{0,2}|^[ \t]*(?:#+\s*)?Scene\s+\d+[^\n]*(?:\n|$)',
            text,
        )
        if len(blocks) > 1:
            blocks = blocks[1:]
        else:
            blocks = re.split(r'\n\s*\n', text.strip())
        scenes = []
        for block in blocks:
            block = re.sub(r'(?i)\*{1,2}(?=(?:Visuals?|Narration|Voiceover|Camera|Lighting)\b)', '\n', block)
            block = re.sub(r'(?i)(Narration|Voiceover|Visuals?)\*+:', r'\1:', block)
            lines = [line.strip(' *') for line in block.splitlines() if line.strip()]
            narration = [line.split(':', 1)[1].strip(' *"') for line in lines
                         if re.match(r'(?i)^(narration|voiceover)\s*:', line)]
            directions = [re.sub(r'(?i)^(visuals?|prompt)\s*:\s*', '', line)
                          for line in lines if not re.match(r'(?i)^(narration|voiceover)\s*:', line)]
            scenes.append({'prompt': ' '.join(directions), 'narration': ' '.join(narration)})
    if not 1 <= len(scenes) <= 3 or any(
        not isinstance(scene, dict) or not isinstance(scene.get('prompt'), str)
        or not scene['prompt'].strip() or not isinstance(scene.get('narration', ''), str)
        for scene in scenes
    ):
        raise ValueError('Use one to three scenes with visual directions and optional Narration lines.')
    return [{'prompt': scene['prompt'].strip(), 'narration': scene.get('narration', '').strip()}
            for scene in scenes]


class LocalJobs:
    def __init__(self, root):
        self.root = Path(root) / 'local-jobs'
        self.legacy = Path(root) / 'editor'

    def directory(self, pid):
        if not re.fullmatch(r'[a-f0-9]{32}', pid):
            raise LookupError('Video job not found')
        current = self.root / pid
        return current if current.exists() else self.legacy / pid

    def read(self, pid):
        path = self.directory(pid) / 'project.json'
        if not path.is_file():
            raise LookupError('Video job not found')
        job = json.loads(path.read_text(encoding='utf-8'))
        if job.get('status') in ('generating', 'rendering') and pid not in ACTIVE:
            job.update(status='interrupted', error='The local engine stopped before finishing.')
            for node in job.get('nodes', {}).values():
                if node['status'] == 'running':
                    node['status'] = 'interrupted'
        return job

    def save(self, job):
        path = self.directory(job['id']) / 'project.json'
        temporary = path.with_suffix('.tmp')
        temporary.write_text(json.dumps(job, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(path)
        return job

    def view(self, job):
        return {key: job[key] for key in (
            'id', 'title', 'kind', 'status', 'progress', 'error', 'nodes', 'exports', 'local_result'
        ) if key in job}

    def listing(self):
        with LOCK:
            paths = sorted((*self.root.glob('*/project.json'), *self.legacy.glob('*/project.json')),
                           key=lambda path: path.stat().st_mtime, reverse=True)
            return [self.view(job) for path in paths if (
                (job := self.read(path.parent.name)).get('kind') or job.get('exports')
                or job.get('local_result') or job.get('local_video_request') or job.get('local_backend_request')
            )]

    def mark(self, job, key, status, message):
        job['nodes'][key] = {'status': status}
        job['progress'] = message
        self.save(job)

    def launch(self, body):
        with LOCK:
            return self._launch(body)

    def _launch(self, body):
        kind = body.get('kind')
        if kind not in ('script', 'video'):
            raise ValueError('Choose Write script or Generate video.')
        state = local_backend.status()
        source = body.get('script' if kind == 'video' else 'brief', '')
        if not isinstance(source, str) or not 3 <= len(source.strip()) <= 12000:
            raise ValueError('Enter between 3 and 12,000 characters.')
        duration = body.get('duration', 15)
        language = body.get('language', 'en')
        voice = body.get('voice', False) is True
        subtitles = body.get('subtitles', False) is True
        if duration not in (15, 30, 45, 60) or language not in ('en', 'ur'):
            raise ValueError('Choose a supported duration and language.')
        if kind == 'script' and not managed_models.installed():
            raise ValueError('Install the built-in script model in Local models.')
        if kind == 'video' and not (state.get('motion_ready') if state.get('builtin') else state['ready']):
            raise ValueError(state['message'])
        scenes = None
        if kind == 'video' and state.get('builtin'):
            if duration != 15:
                raise ValueError('Built-in video generation supports 15 seconds.')
            if voice and language not in state.get('voice_languages', []):
                raise ValueError('Turn off voiceover or select a supported voice language.')
            scenes = pasted_scenes(source)
            if (voice or subtitles) and not any(scene['narration'] for scene in scenes):
                raise ValueError('Add Narration lines to use voiceover or subtitles.')
        nodes = {'script': {'status': 'waiting' if kind == 'script' else 'complete'}}
        if kind == 'video':
            nodes.update(voice={'status': 'waiting' if voice else 'skipped'},
                         visuals={'status': 'waiting'}, render={'status': 'waiting'})
        request = {'brief': source, 'duration': duration, 'language': language,
                   'voice': voice, 'subtitles': subtitles}
        if kind == 'video':
            request['script'] = source
        if managed_models.INSTALL_LOCK.locked():
            raise ValueError('Wait for model setup to finish.')
        with LOCK:
            if ACTIVE:
                raise ValueError('A local job is already running.')
            pid = uuid.uuid4().hex
            (self.root / pid).mkdir(parents=True)
            job = {'id': pid, 'kind': kind, 'title': str(body.get('title', '')).strip()[:120]
                   or ('Local script' if kind == 'script' else 'Local video'),
                   'status': 'generating', 'progress': 'Starting', 'nodes': nodes, 'exports': [],
                   'request': request}
            if scenes:
                job['local_plan'] = scenes
            if kind == 'video':
                job['local_result'] = {'script': source}
            self.save(job)
            ACTIVE.add(pid)

        def work():
            try:
                if kind == 'script':
                    self.mark(job, 'script', 'running', 'Writing your script locally')
                    result = managed_models.script({**request, 'format': 'scenes'})
                    scenes = pasted_scenes(result['script'])
                    result['script'] = '\n\n'.join(
                        f"Scene {i}\nVisuals: {scene['prompt']}\nNarration: {scene['narration']}"
                        for i, scene in enumerate(scenes, 1)
                    )
                    job.update(status='ready', local_result=result)
                    self.mark(job, 'script', 'complete', 'Script ready')
                elif state.get('builtin'):
                    managed_models.video(self, job, request, mark=lambda *args: self.mark(job, *args))
                else:
                    job['nodes'] = {'script': {'status': 'complete'}, 'backend': {'status': 'running'}}
                    job['progress'] = 'Local model server is generating your video'
                    self.save(job)
                    local_backend.generate(self, job, request)
                    self.mark(job, 'backend', 'complete', 'Video ready')
            except Exception as error:
                job.update(status='failed', error=str(error)[:800])
                for node in job['nodes'].values():
                    if node['status'] == 'running':
                        node['status'] = 'failed'
                self.save(job)
            finally:
                with LOCK:
                    ACTIVE.discard(pid)

        response = self.view(job)
        threading.Thread(target=work, daemon=True, name='local-generation').start()
        return response
