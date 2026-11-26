"""Local storage, authenticated automation endpoints and rendered media delivery."""
import json
import os
import sqlite3
import threading
import hmac
import re
import hashlib
import uuid
import time
from urllib.parse import parse_qs, urlsplit
import telemetry
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / 'data'
WORKFLOW_VERSION = 4

def engine_fingerprint():
    digest = hashlib.sha256()
    for name in ['server.py', 'production.py', 'workflow.py', 'creative.py', 'encoding.py', 'telemetry.py', 'review.py', 'editor.py', 'local_backend.py', 'managed_models.py', 'model_worker.py', 'motion_worker.py']:
        digest.update((Path(__file__).parent / name).read_bytes())
    return digest.hexdigest()

LOADED_ENGINE = engine_fingerprint()

def engine_state():
    return {'workflow_version': WORKFLOW_VERSION, 'restart_required': engine_fingerprint() != LOADED_ENGINE}
CHARACTER = {'name': 'Ayaan', 'description': 'Original fictional Pakistani man, 28, warm brown eyes, short black hair, navy kurta, realistic cinematic appearance.', 'voice': 'Urdu · warm, calm narrator', 'reference_status': 'Design brief only; reference images not generated'}
def now(): return datetime.now(timezone.utc).isoformat()

class Studio:
    def __init__(self, path):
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
    def log_message(self, *_): pass
    def do_GET(self): self.handle_request('GET')
    def do_POST(self): self.handle_request('POST')
    def snapshot(self):
        from production import capabilities
        videos=self.studio.all()
        for video in videos:
            directory=self.studio.root/video['id']
            video['assets']=[{'name':f.name,'url':f'/api/media/{video["id"]}/{f.name}','bytes':f.stat().st_size} for f in directory.iterdir() if f.is_file() and re.fullmatch(r'final\.mp4|captions\.srt|scene-[1-6]\.(jpg|png|mp4)|voice-[1-6]\.mp3',f.name)] if directory.exists() else []
        return {'videos':videos,'character':CHARACTER,'providers':capabilities(),'mode':'live',**engine_state(),'billing':telemetry.dashboard(self.studio.store),'publish_platforms':[p.strip() for p in os.getenv('PUBLISH_PLATFORMS','').split(',') if p.strip()]}

    def stream(self):
        query=parse_qs(urlsplit(self.path).query)
        cursor=int(self.headers.get('Last-Event-ID') or query.get('after',['0'])[0])
        self.send_response(200)
        self.send_header('Content-Type','text/event-stream')
        self.send_header('Cache-Control','no-cache, no-transform')
        self.send_header('X-Accel-Buffering','no')
        self.end_headers()
        first=True
        try:
            for _ in range(300):
                with self.studio.store.db() as db:latest=db.execute('SELECT COALESCE(MAX(id),0) FROM events').fetchone()[0]
                if first or latest!=cursor:
                    payload=json.dumps(self.snapshot(),ensure_ascii=False)
                    self.wfile.write(f'id: {latest}\nevent: studio\ndata: {payload}\n\n'.encode());cursor=latest;first=False
                else:self.wfile.write(b': heartbeat\n\n')
                self.wfile.flush();time.sleep(1)
        except (OSError,sqlite3.Error):pass

    def handle_request(self, method):
        try:
            path = self.path.split('?')[0]
            if method == 'POST' and path != '/training/export' and engine_state()['restart_required']:
                self.send_json(409, {'message':'The production engine changed on disk. Restart the app before making any further requests; no API calls were made.'}); return
            token = os.environ.get('AUTOMATION_TOKEN', '')
            requires_auth = path.endswith('/receipt') or os.environ.get('AGENT_HOST', '127.0.0.1') != '127.0.0.1'
            if requires_auth and (not token or not hmac.compare_digest(self.headers.get('X-Automation-Token', ''), token)):
                self.send_json(401, {'message': 'Valid automation token required'}); return
            if method == 'GET' and path == '/events':return self.stream()
            if path.startswith('/editor/') and '/files/' in path and method=='GET':
                import mimetypes
                match=re.fullmatch(r'/editor/([a-f0-9]{32})/files/([a-f0-9]{32}\.(?:mp4|mov|webm|jpg|jpeg|png|mp3|wav|m4a|ogg|zip))',path)
                if not match:raise LookupError('Editor media not found')
                from editor import Editor
                file=Editor(DATA/'editor').directory(match[1])/match[2]
                if not file.is_file():raise LookupError('Editor media not found')
                size=file.stat().st_size;start=0;end=size-1;status=200
                if self.headers.get('Range'):
                    r=re.fullmatch(r'bytes=(\d+)-(\d*)',self.headers['Range'])
                    if not r: self.send_json(416,{'message':'Unsupported range'});return
                    start=int(r[1]);end=min(int(r[2]) if r[2] else end,end);status=206
                    if start>end:self.send_json(416,{'message':'Range out of bounds'});return
                self.send_response(status);self.send_header('Content-Type',mimetypes.guess_type(file.name)[0] or 'application/octet-stream');self.send_header('Content-Length',str(end-start+1));self.send_header('Accept-Ranges','bytes')
                if status==206:self.send_header('Content-Range',f'bytes {start}-{end}/{size}')
                self.end_headers()
                with file.open('rb') as stream:
                    stream.seek(start);remaining=end-start+1
                    while remaining:
                        chunk=stream.read(min(65536,remaining))
                        if not chunk:break
                        self.wfile.write(chunk);remaining-=len(chunk)
                return
            if method == 'GET' and path.startswith('/media/'):
                match = re.fullmatch(r'/media/([a-f0-9]{32})/(final\.mp4|captions\.srt|images\.zip|(?:production-plan|render-report|asset-manifest)\.json|scene-[1-6]\.(?:jpg|png|mp4)|voice-[1-6]\.mp3)', path)
                if not match or not hasattr(self.studio, 'root'): raise LookupError('Media not found')
                file = self.studio.root / match[1] / match[2]
                if not file.is_file(): raise LookupError('Media is not rendered yet')
                size = file.stat().st_size
                start, end, status = 0, size - 1, 200
                if self.headers.get('Range'):
                    r = re.fullmatch(r'bytes=(\d+)-(\d*)', self.headers['Range'])
                    if not r: self.send_json(416, {'message': 'Unsupported range'}); return
                    start, end = int(r[1]), min(int(r[2]) if r[2] else end, end)
                    if start > end: self.send_json(416, {'message': 'Range out of bounds'}); return
                    status = 206
                self.send_response(status)
                mime = {'.mp4':'video/mp4','.srt':'application/x-subrip; charset=utf-8','.json':'application/json; charset=utf-8','.zip':'application/zip','.jpg':'image/jpeg','.png':'image/png','.mp3':'audio/mpeg'}
                self.send_header('Content-Type', mime[file.suffix])
                self.send_header('Accept-Ranges', 'bytes')
                self.send_header('Content-Length', str(end-start+1))
                if status == 206: self.send_header('Content-Range', f'bytes {start}-{end}/{size}')
                self.end_headers()
                with file.open('rb') as stream:
                    stream.seek(start)
                    remaining = end-start+1
                    while remaining:
                        chunk = stream.read(min(65536, remaining))
                        if not chunk: break
                        self.wfile.write(chunk); remaining -= len(chunk)
                return
            body = {}
            if method == 'POST':
                length = int(self.headers.get('Content-Length', '0'))
                if not 0 <= length <= (400000 if path.startswith('/editor') else 65536): raise ValueError('Request too large')
                body = json.loads(self.rfile.read(length) or b'{}')
                if not isinstance(body, dict): raise ValueError('JSON object required')
            path = self.path.split('?')[0]
            if path=='/editor' or path.startswith('/editor/'):
                from editor import Editor
                editor=Editor(DATA/'editor');parts=path.strip('/').split('/')
                if path=='/editor':result=editor.listing() if method=='GET' else editor.create(body)
                elif path=='/editor/runtime' and method=='GET':result=editor.status()
                elif path=='/editor/backend' and method=='GET':
                    import local_backend
                    result=local_backend.status()
                elif path=='/editor/backend' and method=='POST':
                    import local_backend
                    result=local_backend.configure(body)
                elif path=='/editor/setup' and method=='POST':
                    import managed_models
                    result=managed_models.setup(include_video=body.get('include_video') is True)
                elif len(parts)==2 and method=='GET':result=editor.read(parts[1])
                elif len(parts)==3 and method=='POST':
                    pid,action=parts[1:]
                    if action=='save':result=editor.update(pid,body)
                    elif action=='upload':result=editor.upload(pid,body)
                    elif action=='dataset':result=editor.dataset(pid,body)
                    elif action in ['render','generate','backend','script']:result=editor.launch(pid,action,body)
                    else:raise LookupError('Unknown editor action')
                else:raise LookupError('Editor route not found')
            elif method == 'GET' and path == '/health': result = {'status': 'ok', 'mode': 'live', **engine_state()}
            elif method == 'GET' and path == '/studio':
                result = self.snapshot()
            elif method == 'GET' and path == '/billing':result=telemetry.dashboard(self.studio.store)
            elif method == 'POST' and path == '/billing/settings':result=telemetry.configure(self.studio.store,body)
            elif method == 'POST' and path == '/estimate':result=telemetry.quote(self.studio.store,body)
            elif method == 'GET' and re.fullmatch(r'/videos/[a-f0-9]{32}/history',path):result=telemetry.history(self.studio.store,path.split('/')[2])
            elif method == 'POST' and path == '/videos': result = self.studio.create(body)
            elif method == 'POST' and path == '/training/export': result = self.studio.export()
            elif method == 'POST' and len(path.split('/')) == 4 and path.startswith('/videos/'):
                _, _, video_id, action = path.split('/')
                result = self.studio.action(video_id, action, body)
            else: raise LookupError('Route not found')
            self.send_json(200, result)
        except (ValueError, TypeError) as error: self.send_json(400, {'message': str(error)})
        except LookupError as error: self.send_json(404, {'message': str(error)})
        except Exception: self.send_json(500, {'message': 'Internal production service error'})
    def send_json(self, status, result):
        payload = json.dumps(result, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

def main():
    from production import LiveStudio
    Handler.studio = LiveStudio(Studio(DATA / 'studio.sqlite3'), CHARACTER)
    stopped = threading.Event()
    def scheduler():
        while not stopped.wait(1):
            try: Handler.studio.tick()
            except Exception as error: print(f'Scheduler error: {type(error).__name__}', flush=True)
    threading.Thread(target=scheduler, daemon=True).start()
    host = os.environ.get('AGENT_HOST', '127.0.0.1')
    if host != '127.0.0.1' and not os.environ.get('AUTOMATION_TOKEN'): raise SystemExit('AUTOMATION_TOKEN required when binding outside loopback')
    server = ThreadingHTTPServer((host, int(os.environ.get('AGENT_PORT', 8000))), Handler)
    print(f'Python production service http://{host}:{server.server_port}', flush=True)
    try: server.serve_forever()
    except KeyboardInterrupt: pass
    finally: stopped.set(); server.server_close()

if __name__ == '__main__': main()
