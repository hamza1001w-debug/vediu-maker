"""Non-destructive local editor. No cloud generation or paid-provider imports."""
import base64
import copy
import hashlib
import json
import math
import mimetypes
import re
import shutil
import subprocess
import threading
import time
import uuid
import zipfile
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode

LOCK = threading.RLock()
ACTIVE = set()
ID = r'[a-f0-9]{32}'
EXTENSIONS = {'.mp4','.mov','.webm','.jpg','.jpeg','.png','.mp3','.wav','.m4a','.ogg'}

def ident(value):
    if not isinstance(value,str) or not re.fullmatch(ID,value):raise ValueError('Invalid editor ID')
    return value

def number(value,low,high):
    try: value=float(value)
    except (ValueError,TypeError):raise ValueError('Invalid timeline number')
    if not math.isfinite(value) or not low<=value<=high:raise ValueError(f'Value must be between {low} and {high}')
    return value

class Editor:
    def __init__(self,root):
        self.root=Path(root).resolve();self.root.mkdir(parents=True,exist_ok=True)

    def directory(self,pid):return self.root/ident(pid)

    def read(self,pid):
        path=self.directory(pid)/'project.json'
        if not path.exists():raise LookupError('Editor project not found')
        project=json.loads(path.read_text(encoding='utf-8'))
        if project.get('status') in ['rendering','generating'] and pid not in ACTIVE:
            project['status']='interrupted';project['error']='Engine stopped. Saved uploads and timeline are preserved; retry the local operation.'
        return project

    def save(self,p):
        path=self.directory(p['id'])/'project.json';temp=path.with_suffix('.tmp')
        temp.write_text(json.dumps(p,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(path)
        return p

    def listing(self):
        return [self.read(p.parent.name) for p in sorted(self.root.glob('*/project.json'),key=lambda f:f.stat().st_mtime,reverse=True)]

    def create(self,body):
        pid=uuid.uuid4().hex;self.directory(pid).mkdir()
        return self.save({'id':pid,'title':str(body.get('title','Untitled edit'))[:200],'assets':[],'clips':[],'references':[],'music':None,'exports':[],'status':'draft','character_name':'','workflow':{},'bindings':[]})

    def upload(self,pid,body):
        with LOCK:
            p=self.read(pid)
            if p['status'] in ['rendering','generating']:raise ValueError('Wait for the current local job')
            aid=ident(body.get('upload_id'));suffix=Path(str(body.get('name',''))).suffix.lower()
            if any(a['id']==aid for a in p['assets']):raise ValueError('This upload is already finalized; original assets cannot be overwritten')
            if suffix not in EXTENSIONS:raise ValueError('Upload an MP4, MOV, WebM, JPG, PNG or supported audio file')
            raw=base64.b64decode(body.get('chunk',''),validate=True)
            if len(raw)>262144:raise ValueError('Chunk too large')
            offset=int(number(body.get('offset',0),0,512*1024*1024))
            partial=self.directory(pid)/(aid+'.upload')
            if (partial.stat().st_size if partial.exists() else 0)!=offset:raise ValueError('Upload offset mismatch; retry the upload')
            if offset+len(raw)>512*1024*1024:raise ValueError('Maximum file size is 512 MB')
            with partial.open('ab') as stream:stream.write(raw)
            if not body.get('final'):return {'offset':offset+len(raw)}
            path=self.directory(pid)/(aid+suffix)
            # Decode/probe before accepting a file into the library.
            from production import ffmpeg
            check=subprocess.run([ffmpeg(),'-hide_banner','-i',str(partial)],capture_output=True,timeout=30)
            info=check.stderr.decode(errors='replace')
            if 'Video:' not in info and 'Audio:' not in info:raise ValueError('File could not be decoded as media')
            kind='image' if suffix in ['.jpg','.jpeg','.png'] else 'video' if 'Video:' in info else 'audio'
            match=re.search(r'Duration: (\d+):(\d+):([\d.]+)',info)
            duration=sum(float(v)*factor for v,factor in zip(match.groups(),[3600,60,1])) if match else 0
            if kind!='image' and duration<=0:raise ValueError('Media duration could not be detected')
            partial.replace(path)
            with path.open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
            asset={'id':aid,'name':str(body['name'])[:200],'file':path.name,'kind':kind,'duration':duration,'bytes':path.stat().st_size,'caption':'','sha256':digest}
            p['assets'].append(asset);self.save(p);return p

    def update(self,pid,body):
        with LOCK:
            p=self.read(pid)
            if p['status'] in ['rendering','generating']:raise ValueError('Wait for the current local job')
            assets={a['id']:a for a in p['assets']};clips=[]
            for c in body.get('clips',[]):
                a=assets.get(c.get('asset_id'))
                if not a or a['kind']=='audio':raise ValueError('Choose a visual clip')
                start=number(c.get('in',0),0,max(a['duration'],0)) if a['kind']=='video' else 0
                length=number(c.get('duration',5),0.1,600)
                speed=number(c.get('speed',1),0.25,4)
                if a['kind']=='video' and start+length*speed>a['duration']+0.05:raise ValueError('Trim exceeds source length')
                clips.append({'asset_id':a['id'],'in':start,'duration':length,'speed':speed,'volume':number(c.get('volume',1),0,2),'fit':c.get('fit') if c.get('fit') in ['contain','cover'] else 'cover'})
            if len(clips)>100 or sum(c['duration'] for c in clips)>1800:raise ValueError('Maximum timeline: 100 clips / 30 minutes')
            references=body.get('references',[])
            if not isinstance(references,list) or any(r not in assets or assets[r]['kind']=='audio' for r in references):raise ValueError('Invalid character references')
            music=body.get('music')
            if music:
                a=assets.get(music.get('asset_id'))
                if not a or a['kind']!='audio':raise ValueError('Choose an audio asset')
                music={'asset_id':a['id'],'start':number(music.get('start',0),0,1800),'offset':number(music.get('offset',0),0,max(0,a['duration']-.1)),'volume':number(music.get('volume',.3),0,2)}
            for a in p['assets']:a['caption']=str(body.get('captions',{}).get(a['id'],a.get('caption','')))[:4000]
            workflow=body.get('workflow',p.get('workflow',{}))
            if not isinstance(workflow,dict) or len(json.dumps(workflow))>200000:raise ValueError('Use a ComfyUI API-format workflow')
            bindings=body.get('bindings',p.get('bindings',[]))
            if not isinstance(bindings,list) or any(not isinstance(b,dict) for b in bindings):raise ValueError('Bindings must be a JSON array of objects')
            p.update(title=str(body.get('title',p['title']))[:200],character_name=str(body.get('character_name',''))[:200],clips=clips,references=list(dict.fromkeys(references)),music=music,workflow=workflow,bindings=bindings,status='draft',error=None)
            return self.save(p)

    def launch(self,pid,kind,body):
        with LOCK:
            p=self.read(pid)
            if kind=='backend' and not body and p.get('local_video_request'):body=p['local_video_request']
            if ACTIVE:raise ValueError('A local editor job is already running; wait for it to finish')
            if kind=='render' and not p['clips']:raise ValueError('Add clips to the timeline first')
            if kind=='generate' and not p.get('workflow'):raise ValueError('Install a local model and import its ComfyUI API workflow first')
            if kind=='backend':
                import local_backend
                state=local_backend.status()
                if not state['ready']:raise ValueError(state['message'])
            if kind=='script':
                import managed_models
                if not managed_models.installed():raise ValueError('Install the built-in local script model first')
            ACTIVE.add(pid);p.update(status='rendering' if kind=='render' else 'generating',error=None,progress='Starting local job');self.save(p)
        def worker():
            try:
                if kind=='script':
                    import managed_models
                    p['local_result']=managed_models.script(body);p.update(status='ready',progress='Local script saved; video generation was not run');self.save(p)
                elif kind=='backend':
                    import local_backend
                    local_backend.generate(self,p,body)
                elif kind=='render':self.render(p)
                else:self.generate(p,body)
            except Exception as error:
                with LOCK:
                    current=self.read(pid);current.update(status='failed',error=str(error)[:800]);self.save(current)
            finally:ACTIVE.discard(pid)
        threading.Thread(target=worker,daemon=True,name='local-editor').start();return p

    def render(self,p):
        from production import ffmpeg
        d=self.directory(p['id']);assets={a['id']:a for a in p['assets']};token=uuid.uuid4().hex;cuts=[]
        def run(args):
            result=subprocess.run([ffmpeg(),'-y','-v','error','-nostdin',*map(str,args)],cwd=d,capture_output=True,timeout=3600)
            if result.returncode:raise RuntimeError('Local export failed: '+result.stderr.decode(errors='replace')[-600:])
        for index,c in enumerate(p['clips']):
            a=assets[c['asset_id']];out=f'{token}-cut-{index}.mp4';cuts.append(out)
            filters='scale=1080:1920:force_original_aspect_ratio='+('increase,crop=1080:1920' if c['fit']=='cover' else 'decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2')+',setsar=1,fps=30'
            inputs=(['-loop','1','-i',a['file']] if a['kind']=='image' else ['-ss',c['in'],'-i',a['file']])
            speed=c['speed'];tempo=[];remaining=speed
            while remaining>2:tempo.append('atempo=2');remaining/=2
            while remaining<.5:tempo.append('atempo=0.5');remaining/=.5
            tempo.append(f'atempo={remaining}')
            probe=subprocess.run([ffmpeg(),'-hide_banner','-i',str(d/a['file'])],capture_output=True,timeout=30).stderr
            has_audio=a['kind']=='video' and b'Audio:' in probe
            if not has_audio:inputs+=['-f','lavfi','-i','anullsrc=r=48000:cl=stereo']
            run(['-filter_threads','2',*inputs,'-map','0:v:0','-map','0:a:0' if has_audio else '1:a:0','-vf',f'setpts=(PTS-STARTPTS)/{speed},'+filters,'-af',','.join(tempo)+f",volume={c['volume']},apad",'-t',c['duration'],'-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p','-threads','4','-c:a','aac','-ar','48000','-ac','2',out])
            p['progress']=f'Prepared clip {index+1} of {len(p["clips"])}';self.save(p)
        concat=f'{token}.txt';(d/concat).write_text('\n'.join(f"file '{name}'" for name in cuts))
        joined=f'{token}-joined.mp4';run(['-f','concat','-safe','1','-i',concat,'-c','copy',joined])
        part=f'{token}.part.mp4';total=sum(c['duration'] for c in p['clips'])
        if p.get('music'):
            m=p['music'];delay=round(m['start']*1000)
            run(['-i',joined,'-stream_loop','-1','-ss',m['offset'],'-i',assets[m['asset_id']]['file'],'-filter_complex',f"[1:a]volume={m['volume']},adelay={delay}|{delay}[music];[0:a][music]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95[a]",'-map','0:v','-map','[a]','-t',total,'-c:v','copy','-c:a','aac','-movflags','+faststart',part])
        else:run(['-i',joined,'-c','copy','-movflags','+faststart',part])
        run(['-i',part,'-f','null','-'])
        final=f'{token}.mp4';(d/part).replace(d/final)
        p['exports'].append({'file':final,'duration':total,'created_at':time.time()});p.update(status='ready',progress='Export complete');self.save(p)
        for file in [*cuts,concat,joined]:(d/file).unlink(missing_ok=True)

    def dataset(self,pid,body):
        p=self.read(pid)
        if body.get('rights_confirmed') is not True:raise ValueError('Confirm you own or have permission to train on these assets')
        selected=[a for a in p['assets'] if a['id'] in p['references']]
        if not selected or any(not a.get('caption','').strip() for a in selected):raise ValueError('Select character references and write a caption for every reference')
        filename=uuid.uuid4().hex+'.zip';rows=[]
        with zipfile.ZipFile(self.directory(pid)/filename,'w',zipfile.ZIP_DEFLATED) as archive:
            for a in selected:
                archive.write(self.directory(pid)/a['file'],'media/'+a['file']);rows.append({'file_name':'media/'+a['file'],'text':a['caption'],'media_type':a['kind'],'sha256':a['sha256']})
            archive.writestr('metadata.jsonl','\n'.join(json.dumps(r,ensure_ascii=False) for r in rows))
            archive.writestr('README.txt','User-authorized character references. This is a dataset export, not a trained model. Split by source session, remove near-duplicates, and retain a validation set. Image LoRA and video LoRA require different trainers/base models; video files must be prepared for the selected trainer. No external datasets are bundled. Model/license compatibility must be checked before training.')
        return {'url':f'/api/editor/{pid}/files/{filename}','count':len(rows)}

    def comfy(self,path,body=None):
        # Fixed loopback target: never routes local-model requests to a cloud provider.
        req=Request('http://127.0.0.1:8188'+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json'})
        with urlopen(req,timeout=15) as response:return json.loads(response.read(4*1024*1024))

    def status(self):
        try:return {'connected':True,'runtime':'ComfyUI','device':self.comfy('/system_stats').get('devices',[])}
        except Exception:return {'connected':False,'runtime':'ComfyUI','message':'No local model runtime is reachable at 127.0.0.1:8188. Editing and export still work.'}

    def generate(self,p,body):
        workflow=copy.deepcopy(p['workflow']);d=self.directory(p['id'])
        generation_hash=hashlib.sha256(json.dumps({'workflow':workflow,'bindings':p['bindings'],'references':p['references'],'prompt':body.get('prompt')},sort_keys=True).encode()).hexdigest()
        if p.get('local_prompt_id') and p.get('local_generation_hash')!=generation_hash:raise ValueError('A previous local generation is still tracked. Retry the same prompt/workflow to reconnect, or create a new edit for a separate generation.')
        references={}
        for aid in p['references']:
            a=next(a for a in p['assets'] if a['id']==aid)
            if a['kind'] not in ['image','video']:continue
            if (d/a['file']).stat().st_size>64*1024*1024:raise ValueError('Trim reference media below 64 MB before sending it to the local model runtime')
            boundary=uuid.uuid4().hex
            content=(f'--{boundary}\r\nContent-Disposition: form-data; name="image"; filename="{a["file"]}"\r\nContent-Type: {mimetypes.guess_type(a["file"])[0]}\r\n\r\n').encode()+(d/a['file']).read_bytes()+f'\r\n--{boundary}--\r\n'.encode()
            req=Request('http://127.0.0.1:8188/upload/image',data=content,headers={'Content-Type':'multipart/form-data; boundary='+boundary})
            with urlopen(req,timeout=60) as response:r=json.loads(response.read())
            references[aid]=('/'.join([r.get('subfolder',''),r['name']])).lstrip('/')
        prompt=str(body.get('prompt','')).strip()
        if not prompt:raise ValueError('Enter a generation prompt')
        bound_prompt=False
        for binding in p['bindings']:
            node=str(binding.get('node',''));field=binding.get('input');kind=binding.get('source')
            if node not in workflow or field not in workflow[node].get('inputs',{}):raise ValueError('Binding does not match an API workflow input')
            if kind=='prompt':value=prompt;bound_prompt=True
            elif kind=='reference':
                if binding.get('asset_id') not in references:raise ValueError('Reference binding must point to a selected image or video')
                value=references[binding['asset_id']]
            else:raise ValueError('Binding source must be prompt or reference')
            workflow[node]['inputs'][field]=value
        if not bound_prompt:raise ValueError('Map a prompt input in local model bindings first')
        # Allow installed local nodes only; API/cloud nodes are explicitly rejected.
        classes={str(v.get('class_type','')) for v in workflow.values() if isinstance(v,dict)}
        installed=self.comfy('/object_info')
        if any(c not in installed or installed[c].get('api_node') or re.search(r'api|openai|xai|cloud|bfl|kling|luma|runway',c,re.I) for c in classes):raise ValueError('Workflow must use installed local nodes only; cloud/API nodes are disabled')
        if not p.get('local_prompt_id'):
            result=self.comfy('/prompt',{'prompt':workflow,'client_id':p['id']})
            if not result.get('prompt_id'):raise RuntimeError('Local model rejected the workflow')
            p['local_prompt_id']=result['prompt_id'];p['local_generation_hash']=generation_hash;self.save(p)
        prompt_id=p['local_prompt_id'];p['progress']='Local model queued / running';self.save(p)
        for _ in range(3600):
            history=self.comfy('/history/'+prompt_id).get(prompt_id)
            if history:
                if history.get('status',{}).get('status_str')=='error':
                    p.pop('local_prompt_id',None);self.save(p)
                    raise RuntimeError('ComfyUI generation failed; inspect its local console. Saved assets are preserved.')
                outputs=[]
                for output in history.get('outputs',{}).values():
                    for key in ['images','gifs','videos']:
                        outputs.extend(v for v in output.get(key,[]) if v.get('type')=='output')
                if not outputs:raise RuntimeError('Workflow completed without a saved image/video output')
                saved_outputs=0
                for output in outputs:
                    suffix=Path(output['filename']).suffix.lower()
                    if suffix not in EXTENSIONS:continue
                    aid=uuid.uuid4().hex;file=aid+suffix
                    req=Request('http://127.0.0.1:8188/view?'+urlencode({k:output.get(k,'') for k in ['filename','subfolder','type']}))
                    with urlopen(req,timeout=120) as response,(d/(file+'.part')).open('wb') as target:
                        size=0
                        while True:
                            chunk=response.read(65536)
                            if not chunk:break
                            size+=len(chunk)
                            if size>512*1024*1024:raise RuntimeError('Local output exceeds the 512 MB import limit; original assets are preserved')
                            target.write(chunk)
                    (d/(file+'.part')).replace(d/file)
                    from production import media_duration
                    kind='image' if suffix in ['.png','.jpg','.jpeg'] else 'video'
                    with (d/file).open('rb') as stream:digest=hashlib.file_digest(stream,'sha256').hexdigest()
                    p['assets'].append({'id':aid,'file':file,'name':'Local model result','kind':kind,'duration':0 if kind=='image' else media_duration(d/file),'caption':prompt,'sha256':digest,'bytes':(d/file).stat().st_size})
                    saved_outputs+=1
                if not saved_outputs:raise RuntimeError('Local workflow saved no supported image or video files')
                p.pop('local_prompt_id',None);p.update(status='ready',progress='Local model output saved');self.save(p);return
            time.sleep(2)
        raise RuntimeError('Local generation is still queued. Retry to reconnect to the saved job; no duplicate submission is required.')
