"""Local storage, authenticated automation endpoints and rendered media delivery."""
import json
import os
import sqlite3
import hmac
import re
import hashlib
import uuid
import local_backend
import managed_models
from local_jobs import ACTIVE, LOCK, LocalJobs
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'data'
WORKFLOW_VERSION = 4

def engine_fingerprint():
    digest = hashlib.sha256()
    for name in ['server.py', 'media_tools.py', 'local_jobs.py', 'local_backend.py', 'managed_models.py', 'model_worker.py', 'motion_worker.py']:
        digest.update((Path(__file__).parent / name).read_bytes())
    return digest.hexdigest()

LOADED_ENGINE = engine_fingerprint()

def engine_state():
    return {'workflow_version': WORKFLOW_VERSION, 'restart_required': engine_fingerprint() != LOADED_ENGINE}
CHARACTER = {'name': 'Ayaan', 'description': 'Original fictional Pakistani man, 28, warm brown eyes, short black hair, navy kurta, realistic cinematic appearance.'}

def now(): return datetime.now(timezone.utc).isoformat()

class Studio:
    def __init__(self, path):
        import telemetry
        self.path = path
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS videos (id TEXT PRIMARY KEY, payload TEXT NOT NULL)')
            db.execute('CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, video_id TEXT, kind TEXT, created_at TEXT)')
            telemetry.initialize(db)

    @contextmanager
    def db(self):
        db = sqlite3.connect(self.path, timeout=15)
        try:
            db.execute('PRAGMA journal_mode=WAL')
            with db:
                yield db
        finally:
            db.close()

    def all(self):
        with self.db() as db:
            return [json.loads(r[0]) for r in db.execute('SELECT payload FROM videos ORDER BY rowid DESC')]

    def save(self, db, video, event):
        import telemetry
        previous=db.execute('SELECT payload FROM videos WHERE id=?',(video['id'],)).fetchone()
        old=json.loads(previous[0]) if previous else {}
        video['updated_at'] = now()
        for key,state in video.get('nodes',{}).items():
            before=old.get('nodes',{}).get(key,{})
            if state.get('status')=='running' and not state.get('started_at'):state['started_at']=now()
            if before.get('started_at') and not state.get('started_at'):state['started_at']=before['started_at']
            if state.get('status') in ['complete','failed','skipped'] and not state.get('completed_at'):state['completed_at']=now()
            if state!=before:
                if state.get('error'):state['error']=telemetry.clean(state['error'])
                db.execute('INSERT INTO execution_history(video_id,execution_id,node,kind,payload,created_at) VALUES(?,?,?,?,?,?)',(video['id'],video.get('execution_id',video['id']),key,key+'_'+state.get('status','waiting'),json.dumps(state,ensure_ascii=False),now()))
        if video.get('error'):video['error']=telemetry.clean(video['error'])
        db.execute('INSERT INTO execution_history(video_id,execution_id,node,kind,payload,created_at) VALUES(?,?,?,?,?,?)',(video['id'],video.get('execution_id',video['id']),'workflow',event,json.dumps({'status':video['status'],'error':video.get('error')},ensure_ascii=False),now()))
        db.execute('INSERT INTO videos VALUES (?,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload', (video['id'], json.dumps(video, ensure_ascii=False)))
        db.execute('INSERT INTO events(video_id,kind,created_at) VALUES (?,?,?)', (video['id'], event, now()))

    def backup(self):
        directory = Path(self.path).parent / 'backups'
        directory.mkdir(parents=True, exist_ok=True)
        path = directory / ('database-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8] + '.sqlite3')
        with self.db() as source:
            target = sqlite3.connect(path)
            try: source.backup(target)
            finally: target.close()
        return path

class Handler(BaseHTTPRequestHandler):
    studio = None
    database = None
    media_root = DATA / "media"

    def log_message(self, *_):
        pass

    def do_GET(self):
        self.handle_request('GET')

    def do_POST(self):
        self.handle_request('POST')

    def previous_jobs(self):
        if self.studio is not None:
            videos = self.studio.all()
        elif self.database and self.database.is_file():
            with closing(sqlite3.connect(self.database.as_uri() + '?mode=ro', uri=True)) as db:
                videos = [json.loads(row[0]) for row in db.execute('SELECT payload FROM videos ORDER BY rowid DESC')]
        else:
            return []
        jobs = []
        for video in videos:
            pid = video['id']
            if not re.fullmatch(r'[a-f0-9]{32}', pid):
                continue
            nodes = {key: {'status': node.get('status', 'waiting')}
                     for key, node in video.get('nodes', {}).items()}
            status = video['status']
            if status in ('queued', 'writing', 'generating', 'rendering', 'dispatching'):
                status = 'interrupted'
            if status in ('paused', 'interrupted', 'cancelled'):
                for node in nodes.values():
                    if node['status'] == 'running':
                        node['status'] = status
            job = {'id': pid, 'kind': 'previous', 'title': video.get('title', 'Previous production'),
                   'status': status, 'error': video.get('error'), 'nodes': nodes}
            if (self.media_root / pid / 'final.mp4').is_file():
                job['video_url'] = f'/api/media/{pid}/final.mp4'
            jobs.append(job)
        return jobs

    def video_file(self, path, jobs):
        local = re.fullmatch(r'/local/files/([a-f0-9]{32})/([a-f0-9]{32}\.mp4)', path)
        previous = re.fullmatch(r'/media/([a-f0-9]{32})/final\.mp4', path)
        if local:
            job = jobs.read(local[1])
            if not any(export['file'] == local[2] for export in job.get('exports', [])):
                raise LookupError('Video file not found')
            file = jobs.directory(local[1]) / local[2]
        elif previous:
            file = getattr(self.studio, 'root', self.media_root) / previous[1] / 'final.mp4'
        else:
            raise LookupError('Video file not found')
        if not file.is_file():
            raise LookupError('Video file not found')
        size = file.stat().st_size
        start, end, status = 0, size - 1, 200
        if self.headers.get('Range'):
            match = re.fullmatch(r'bytes=(\d*)-(\d*)', self.headers['Range'])
            if match and match[1]:
                start = int(match[1])
                end = min(end, int(match[2])) if match[2] else end
            elif match and match[2]:
                start = max(0, size - int(match[2]))
            else:
                start = size
            if start > end:
                self.send_json(416, {'message': 'Range unavailable'})
                return
            status = 206
        self.send_response(status)
        self.send_header('Content-Type', 'video/mp4')
        self.send_header('Accept-Ranges', 'bytes')
        self.send_header('Content-Length', str(end - start + 1))
        if status == 206:
            self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
        self.end_headers()
        with file.open('rb') as stream:
            stream.seek(start)
            remaining = end - start + 1
            while remaining:
                chunk = stream.read(min(65536, remaining))
                if not chunk:
                    break
                self.wfile.write(chunk)
                remaining -= len(chunk)

    def handle_request(self, method):
        try:
            path = self.path.split('?')[0]
            token = os.environ.get('AUTOMATION_TOKEN', '')
            if path.endswith('/receipt') or os.environ.get('AGENT_HOST', '127.0.0.1') != '127.0.0.1':
                if not token or not hmac.compare_digest(self.headers.get('X-Automation-Token', ''), token):
                    self.send_json(401, {'message': 'Valid automation token required'})
                    return
            jobs = LocalJobs(DATA)
            if method == 'GET' and path.startswith(('/local/files/', '/media/')):
                return self.video_file(path, jobs)
            body = {}
            if method == 'POST':
                if engine_state()['restart_required']:
                    self.send_json(409, {'message': 'Restart the local app to load the updated engine.'})
                    return
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 <= length <= 100000:
                    raise ValueError('Request too large')
                body = json.loads(self.rfile.read(length) or b'{}')
                if not isinstance(body, dict):
                    raise ValueError('JSON object required')
            if path == '/health' and method == 'GET':
                result = {'status': 'ok', 'mode': 'local', **engine_state()}
            elif path == '/local/jobs':
                result = jobs.listing() + self.previous_jobs() if method == 'GET' else jobs.launch(body)
            elif path == '/local/models':
                if method == 'GET':
                    result = local_backend.status()
                else:
                    with LOCK:
                        if ACTIVE:
                            raise ValueError('Wait for the running job before changing models.')
                        result = local_backend.configure(body)
            elif path == '/local/setup' and method == 'POST':
                with LOCK:
                    if ACTIVE:
                        raise ValueError('Wait for the running job before setting up models.')
                    local_backend.configure({'builtin': True})
                    result = managed_models.setup(include_video=True)
            else:
                raise LookupError('Route not found')
            self.send_json(200, result)
        except (BrokenPipeError, ConnectionResetError):
            pass
        except (ValueError, TypeError) as error:
            self.send_json(400, {'message': str(error)})
        except LookupError as error:
            self.send_json(404, {'message': str(error)})
        except Exception as error:
            print(f'Local request error: {type(error).__name__}', flush=True)
            self.send_json(500, {'message': 'Local generation service error'})

    def send_json(self, status, result):
        payload = json.dumps(result, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)


def main():
    Handler.database = DATA / 'studio.sqlite3'
    host = os.environ.get('AGENT_HOST', '127.0.0.1')
    if host != '127.0.0.1' and not os.environ.get('AUTOMATION_TOKEN'):
        raise SystemExit('AUTOMATION_TOKEN required when binding outside loopback')
    server = ThreadingHTTPServer((host, int(os.environ.get('AGENT_PORT', 8000))), Handler)
    print(f'Local generation service http://{host}:{server.server_port}', flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == '__main__':
    main()
