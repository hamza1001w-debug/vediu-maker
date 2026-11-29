"""Built-in model lifecycle; no model-server address or paid API is required."""
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
import uuid

ROOT=Path(__file__).resolve().parents[2]
MODEL=ROOT/'data'/'models'/'qwen3-0.6b'
STATE=ROOT/'data'/'models'/'setup.json'
WORKER=Path(__file__).with_name('model_worker.py')
BUSY=threading.Lock()
INSTALL_LOCK=threading.Lock()

def python():return ROOT/'.venv-models'/('Scripts/python.exe' if os.name=='nt' else 'bin/python')

def write(state):
    STATE.parent.mkdir(parents=True,exist_ok=True)
    temp=STATE.with_suffix('.tmp');temp.write_text(json.dumps(state),encoding='utf-8');temp.replace(STATE)

def installed():return (MODEL/'config.json').exists() and (MODEL/'model.safetensors').exists() and (MODEL/'tokenizer.json').exists() and (MODEL/'installed.json').exists()

def motion_installed():
    marker=ROOT/'data/models/animatediff-lightning/installed.json'
    try:return json.loads(marker.read_text()).get('inference_verified') is True and (ROOT/'data/models/sd15/unet/diffusion_pytorch_model.fp16.safetensors').exists()
    except (OSError,ValueError):return False

def status():
    setup={}
    if STATE.exists():
        try:setup=json.loads(STATE.read_text())
        except (ValueError,OSError):pass
    if setup.get('status')=='installing' and not INSTALL_LOCK.locked():setup={'status':'interrupted','message':'Setup stopped before completion. Run automatic setup to resume downloaded files.'}
    ready=installed() and motion_installed()
    return {'provider':'local','builtin':True,'ready':ready,'script_ready':installed(),'motion_ready':motion_installed(),'voice_languages':['en'] if os.name=='nt' else [],'models':{'script':'Qwen3-0.6B (CPU)' if installed() else 'Not installed','video':'AnimateDiff-Lightning / CPU draft' if motion_installed() else 'Not installed','voice':'Windows offline English speech' if os.name=='nt' else 'Unavailable'},'setup':setup,'message':'Built-in CPU draft motion models are installed. Generation can be very slow; this is not a production-quality GPU model.' if ready else 'Automatic local model setup is available; no model server address is needed. Script and motion weights install separately.','hardware_note':'Detected host: about 15 GB RAM and AMD integrated graphics. CPU draft resolution is 256 × 384; output is upscaled, with 16 generated frames per scene.'}

def setup(include_video=False):
    if not INSTALL_LOCK.acquire(blocking=False):return status()
    write({'status':'installing','message':'Preparing isolated model environment'})
    def worker():
        try:
            py=python();log=STATE.parent/'setup.log'
            with log.open('ab') as stream:
                if not py.exists():subprocess.run([sys.executable,'-m','venv',str(ROOT/'.venv-models')],check=True,stdout=stream,stderr=stream)
                probe=subprocess.run([str(py),'-c','import torch,transformers,lmformatenforcer'],capture_output=True)
                if probe.returncode:
                    write({'status':'installing','message':'Installing CPU inference dependencies; see data/models/setup.log'})
                    subprocess.run([str(py),'-m','pip','install','torch==2.15.0+cpu','--index-url','https://download.pytorch.org/whl/cpu'],stdout=stream,stderr=stream,check=True,timeout=1800)
                    subprocess.run([str(py),'-m','pip','install','transformers==5.23.0','huggingface-hub==2.4.0','safetensors==0.8.0','lm-format-enforcer==0.11.3'],stdout=stream,stderr=stream,check=True,timeout=1800)
                write({'status':'installing','message':'Downloading Qwen3-0.6B weights (about 1.2 GB); this uses internet data, no API credits'})
                subprocess.run([str(py),str(WORKER),'install'],stdout=stream,stderr=stream,check=True,timeout=7200)
            if include_video:
                with log.open('ab') as stream:
                    write({'status':'installing','message':'Installing CPU draft motion models (several GB). This profile is slow and lower quality than GPU production models.'})
                    subprocess.run([str(py),'-m','pip','install','diffusers==0.43.0','pillow==13.0.0','accelerate==1.15.0','scipy==1.18.1','imageio==2.38.1','imageio-ffmpeg==0.8.1'],stdout=stream,stderr=stream,check=True,timeout=1800)
                    subprocess.run([str(py),str(WORKER.with_name('motion_worker.py')),'install'],stdout=stream,stderr=stream,check=True,timeout=14400)
            write({'status':'ready','message':'Local model setup completed'})
        except Exception as error:write({'status':'failed','message':f'Setup did not complete ({type(error).__name__}). Downloaded files are retained; see data/models/setup.log and retry.'})
        finally:INSTALL_LOCK.release()
    threading.Thread(target=worker,daemon=True,name='model-setup').start();return status()

def script(body):
    if not installed():raise ValueError('Run automatic local setup first')
    if not BUSY.acquire(blocking=False):raise ValueError('The CPU model is already writing a script; wait for it to finish')
    try:
        brief=str(body.get('brief','')).strip()
        if len(brief)<3:raise ValueError('Enter a production brief')
        duration=body.get('duration',15)
        if duration not in [15,30,45,60]:raise ValueError('Choose 15, 30, 45 or 60 seconds')
        if body.get('language','en') not in ['en','ur']:raise ValueError('Choose English or Urdu')
        request={'brief':brief,'duration':duration,'language':body.get('language','en'),'format':body.get('format')}
        result=subprocess.run([str(python()),str(WORKER),'script'],input=json.dumps(request),text=True,encoding='utf-8',capture_output=True,timeout=600,env={**os.environ,'HF_HUB_OFFLINE':'1','HF_HUB_DISABLE_TELEMETRY':'1'})
        if result.returncode:
            STATE.parent.mkdir(parents=True,exist_ok=True)
            with (STATE.parent/'setup.log').open('a',encoding='utf-8') as log:log.write(result.stderr[-10000:]+'\n')
            raise ValueError('Local model inference failed. Original productions were preserved; check data/models/setup.log or rerun model setup.')
        response=json.loads(result.stdout)
        destination=ROOT/'data'/'local-scripts';destination.mkdir(parents=True,exist_ok=True)
        response['id']=uuid.uuid4().hex;(destination/(response['id']+'.json')).write_text(json.dumps({**request,**response},ensure_ascii=False,indent=2),encoding='utf-8')
        return response
    finally:BUSY.release()

def video(editor,p,body,mark=None):
    import re
    from media_tools import run_ffmpeg, media_duration, timestamp
    if not motion_installed():raise ValueError('Install the built-in CPU draft motion model first')
    if body.get('duration',15)!=15:raise ValueError('Built-in CPU draft motion currently supports 15 seconds. Use a full model backend for longer videos.')
    if body.get('voice',True) and (body.get('language','en')!='en' or os.name!='nt'):raise ValueError('Built-in offline voice is English on Windows. Disable voice for Urdu or connect a compatible Urdu voice model.')
    directory=editor.directory(p['id'])
    p['local_video_request']=body;editor.save(p)
    if not p.get('local_plan'):
        p['progress']='Writing a structured script locally';editor.save(p)
        result=script({**body,'format':'scenes'})
        raw=re.sub(r'^```(?:json)?\s*|\s*```$','',result['script'].strip())
        try:scenes=json.loads(raw)['scenes']
        except (ValueError,KeyError,TypeError):
            p['local_result']=result;editor.save(p)
            raise ValueError('Small local model returned an invalid scene plan. Its draft was preserved in Exports. Retry scriptwriting; no video computation was started.')
        if not isinstance(scenes,list) or len(scenes)!=3 or any(not isinstance(s,dict) or not isinstance(s.get('narration'),str) or not isinstance(s.get('prompt'),str) or not s['prompt'].strip() for s in scenes):raise ValueError('Local scene plan did not validate; motion generation was not started')
        p['local_plan']=scenes;p['local_result']=result;editor.save(p)
    scenes=p['local_plan']
    scene_seconds = 15 / len(scenes)

    def stage(key, status, message):
        if mark:
            mark(key, status, message)
        else:
            p['progress'] = message
            editor.save(p)

    if not BUSY.acquire(blocking=False):raise ValueError('Local model is busy; retry when it finishes')
    try:
        if body.get('voice',True):
            stage('voice', 'running', 'Creating offline voiceover')
            text=directory/'narration.txt';text.write_text(' '.join(s['narration'] for s in scenes),encoding='utf-8')
            wav=directory/'narration.wav'
            command="$ErrorActionPreference='Stop'; Add-Type -AssemblyName System.Speech; $taskNarrator=New-Object System.Speech.Synthesis.SpeechSynthesizer; if($taskNarrator.GetInstalledVoices().Count -eq 0){throw 'No offline Windows voice is available'}; $taskNarrator.SetOutputToWaveFile($env:ROSHNI_VOICE_OUTPUT); $taskNarrator.Speak([IO.File]::ReadAllText($env:ROSHNI_VOICE_TEXT)); $taskNarrator.Dispose()"
            subprocess.run(['powershell','-NoProfile','-NonInteractive','-Command',command],check=True,capture_output=True,timeout=120,env={**os.environ,'ROSHNI_VOICE_TEXT':str(text),'ROSHNI_VOICE_OUTPUT':str(wav)})
            voice_length=media_duration(wav)
            if voice_length>18:raise ValueError('Local narration is too long. The script is preserved; motion computation has not started. Shorten the script before rendering to avoid cutting speech.')
            stage('voice', 'complete', 'Voiceover ready')
        stage('visuals', 'running', 'Preparing scenes')
        for i,scene in enumerate(scenes):
            folder=directory/f'motion-{i}';folder.mkdir(exist_ok=True)
            if not (folder/'frames.json').exists():
                stage('visuals', 'running', f'Generating scene {i+1} of {len(scenes)} on CPU')
                with (folder/'inference.log').open('a',encoding='utf-8') as log:
                    job=subprocess.run([str(python()),str(WORKER.with_name('motion_worker.py')),'generate'],input=json.dumps({'prompt':scene['prompt'],'directory':str(folder),'seed':42+i}),text=True,encoding='utf-8',stdout=subprocess.PIPE,stderr=log,timeout=7200,env={**os.environ,'HF_HUB_OFFLINE':'1'})
                if job.returncode:raise ValueError(f'CPU motion inference failed for scene {i+1}. See its inference.log. Completed scenes and the script are preserved.')
                (folder/'frames.json').write_text(job.stdout,encoding='utf-8')
            cut=f'local-cut-{i}.mp4'
            if not (directory/cut).exists():
                run_ffmpeg(['-framerate',str(16 / scene_seconds),'-i',f'motion-{i}/%03d.png','-vf','fps=30,scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280','-t',str(scene_seconds),'-c:v','libx264','-preset','veryfast','-pix_fmt','yuv420p',cut],directory)
        stage('visuals', 'complete', 'Scenes ready')
        stage('render', 'running', 'Assembling and checking the MP4')
        (directory/'local-concat.txt').write_text('\n'.join(f"file 'local-cut-{i}.mp4'" for i in range(len(scenes))))
        run_ffmpeg(['-f','concat','-safe','1','-i','local-concat.txt','-c','copy','local-joined.mp4'],directory)
        inputs=['-i','local-joined.mp4'];audio=['-an']
        if body.get('voice',True):
            inputs+=['-i','narration.wav'];speed=max(1,voice_length/15)
            audio=['-map','0:v','-map','1:a','-af',f'atempo={speed},apad','-c:a','aac']
        filters=[]
        if body.get('subtitles',False):
            (directory/'local-captions.srt').write_text('\n'.join(f"{i+1}\n{timestamp(i*scene_seconds)} --> {timestamp((i+1)*scene_seconds)}\n{s['narration']}\n" for i,s in enumerate(scenes)),encoding='utf-8')
            filters=['-vf',"subtitles=local-captions.srt:force_style='FontSize=18,MarginV=60'",'-c:v','libx264','-preset','veryfast']
        else:filters=['-c:v','copy']
        filename=uuid.uuid4().hex+'.mp4';part=filename+'.part.mp4'
        run_ffmpeg([*inputs,*audio,*filters,'-t','15','-movflags','+faststart',part],directory)
        run_ffmpeg(['-i',part,'-f','null','-'],directory);(directory/part).replace(directory/filename)
        p['exports'].append({'file':filename,'duration':media_duration(directory/filename),'created_at':time.time()});p.update(status='ready');stage('render', 'complete', 'Video ready')
    finally:BUSY.release()
