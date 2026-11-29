"""Full local-model backend adapter. Never uses paid-provider telemetry or keys."""
import base64
import json
import os
import uuid
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, build_opener, HTTPRedirectHandler

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):raise ValueError('Local backend redirects are disabled')

CONFIG=Path(__file__).resolve().parents[2]/'data'/'local-backend.json'

def configured_url():
    if CONFIG.exists():
        return str(json.loads(CONFIG.read_text(encoding='utf-8')).get('url','')).strip()
    return os.getenv('LOCAL_MODEL_URL','').strip()

def validate_url(url):
    url=str(url).strip().rstrip('/')
    if not url:raise ValueError('No local model server is connected. Enter its address below and choose Save & test connection.')
    parsed=urlsplit(url)
    if parsed.scheme!='http' or parsed.hostname not in ['127.0.0.1','localhost','::1'] or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError('LOCAL_MODEL_URL must be an HTTP loopback address on this computer')
    return url

def endpoint():return validate_url(configured_url())

def configure(body):
    if body.get('builtin') is True:
        CONFIG.parent.mkdir(parents=True,exist_ok=True)
        CONFIG.write_text(json.dumps({'mode':'builtin'}),encoding='utf-8')
        return status()
    url=validate_url(body.get('url',''))
    if urlsplit(url).port in [3000,4000,8000]:raise ValueError('That port belongs to this dashboard or its production service. Enter the separate model server address.')
    CONFIG.parent.mkdir(parents=True,exist_ok=True)
    temp=CONFIG.with_suffix('.tmp');temp.write_text(json.dumps({'url':url}),encoding='utf-8');temp.replace(CONFIG)
    return status()

def call(path,body=None,timeout=5):
    request=Request(endpoint()+path,data=None if body is None else json.dumps(body,ensure_ascii=False).encode(),headers={'Content-Type':'application/json'})
    with build_opener(NoRedirect()).open(request,timeout=timeout) as response:
        raw=response.read(180*1024*1024+1)
        if len(raw)>180*1024*1024:raise ValueError('Local response is too large')
        return json.loads(raw)

def status():
    if not configured_url():
        import managed_models
        return {**managed_models.status(),'url':''}
    result=_status()
    try:result['url']=configured_url()
    except Exception:result['url']=''
    return result

def _status():
    try:
        result=call('/health')
        ready=result.get('ready') is True
        import managed_models
        return {'ready':ready,'script_ready':managed_models.installed(),'provider':'local','models':result.get('models',{}),'message':'Local model server is ready.' if ready else 'Your backend is reachable but has not reported ready=true. Load your script, video and voice models first.'}
    except ValueError as error:return {'ready':False,'provider':'local','message':str(error)}
    except Exception:return {'ready':False,'provider':'local','message':'No compatible model server responded at the saved address. Start your model server, then test again.'}

def generate(editor,p,body):
    if not configured_url():
        import managed_models
        return managed_models.video(editor,p,body)
    from media_tools import ffmpeg, media_duration
    import subprocess
    brief=str(body.get('brief','')).strip()
    if len(brief)<3:raise ValueError('Enter your production brief')
    duration=body.get('duration',30)
    if duration not in [15,30,45,60]:raise ValueError('Choose 15, 30, 45 or 60 seconds')
    request_id=uuid.uuid4().hex
    payload={'request_id':request_id,'brief':brief,'duration':duration,'language':body.get('language','en'),'voice':body.get('voice',True),'subtitles':body.get('subtitles',False),'provider':'local','allow_cloud':False}
    if body.get('script'):
        payload['script'] = body['script']
    p['local_backend_request']=payload;editor.save(p)
    result=call('/generate',payload,timeout=3600)
    if not isinstance(result.get('video_base64'),str):raise ValueError('Your backend must return video_base64 containing its completed MP4; see docs/LOCAL_BACKEND.md')
    raw=base64.b64decode(result['video_base64'],validate=True)
    if not raw or len(raw)>128*1024*1024:raise ValueError('Local MP4 must be between 1 byte and 128 MB')
    name=uuid.uuid4().hex+'.mp4';d=editor.directory(p['id']);part=d/(name+'.part')
    part.write_bytes(raw)
    check=subprocess.run([ffmpeg(),'-v','error','-i',str(part),'-f','null','-'],capture_output=True,timeout=300)
    if check.returncode:raise ValueError('Local backend returned an invalid MP4; existing files are preserved')
    actual=media_duration(part);part.replace(d/name)
    p['exports'].append({'file':name,'duration':actual,'created_at':__import__('time').time()})
    p['local_result']={'script':body.get('script') or result.get('script'),'models':result.get('models',{})}
    p.update(status='ready',progress='Your local backend video is ready');editor.save(p)
