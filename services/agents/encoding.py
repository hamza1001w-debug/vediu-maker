"""CPU-aware parallel local rendering, atomic outputs and measurable delivery QA."""
import hashlib
import json
import re
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from creative import cpu_profile


def delivery_qa(path,voice):
    from production import ffmpeg
    process=subprocess.run([ffmpeg(),'-hide_banner','-i',str(path),'-f','null','-'],capture_output=True,timeout=180)
    text=process.stderr.decode(errors='replace')
    checks={'full_decode':process.returncode==0,'vertical_1080p':'1080x1920' in text,'h264':'Video: h264' in text,'audio_present':'Audio:' in text}
    if not checks['full_decode'] or not checks['vertical_1080p'] or not checks['h264'] or (voice and not checks['audio_present']):
        raise RuntimeError('Local delivery validation failed. Original paid assets and any previous final video are preserved.')
    return checks


def motion_sample(path):
    from production import ffmpeg
    process=subprocess.run([ffmpeg(),'-v','error','-i',str(path),'-vf','fps=1,scale=64:64','-frames:v','3','-f','framemd5','-'],capture_output=True,timeout=60)
    values=[line.rsplit(',',1)[-1].strip() for line in process.stdout.decode(errors='replace').splitlines() if line and not line.startswith('#')]
    return {'sampled_frames':len(values),'distinct_frames':len(set(values)),'warning':'Sampled frames show little or no visible change; inspect this motion clip.' if len(values)>1 and len(set(values))<2 else None}


def render_project(directory,scenes,target_duration=None,voice=True,subtitles=True,prefer_video=False,quality='standard',on_progress=None):
    from production import media_duration,render_timing,run_ffmpeg,timestamp
    progress=on_progress or (lambda *args,**kwargs:None)
    started=time.monotonic();directory=Path(directory);resources=cpu_profile()
    if not scenes:raise ValueError('No scenes to render')
    durations=[media_duration(directory/f'voice-{s["id"]}.mp3') for s in scenes] if voice else [float(target_duration or 30)/len(scenes)]*len(scenes)
    target,speed,lengths=render_timing(durations,target_duration)
    preset,crf={'economy':('veryfast','24'),'standard':('fast','20'),'high':('slow','18')}.get(quality,('fast','20'))
    threads=resources['threads_per_worker']

    def cut(args):
        scene,length=args;sid=scene['id']
        image=next((directory/f'scene-{sid}.{ext}' for ext in ['png','jpg'] if (directory/f'scene-{sid}.{ext}').is_file()),None)
        source=image if image and not prefer_video else directory/f'scene-{sid}.mp4'
        if not source.is_file():raise RuntimeError(f'Scene {sid} visual is missing; no paid replacement was requested')
        audio=directory/f'voice-{sid}.mp3'
        signature={'source':hashlib.sha256(source.read_bytes()).hexdigest(),'voice':hashlib.sha256(audio.read_bytes()).hexdigest() if voice else None,'duration':length,'speed':speed,'quality':quality,'revision':1}
        stamp=directory/f'cut-{sid}.json';final=directory/f'cut-{sid}.mp4'
        if stamp.exists() and final.exists():
            try:
                saved=json.loads(stamp.read_text())
                if saved['signature']==signature and saved['bytes']==final.stat().st_size:return {'scene':sid,'reused':True}
            except (ValueError,KeyError):pass
        if source.suffix in ['.png','.jpg']:
            frames=max(2,round(length*30))
            filters=f"scale=2160:3840:force_original_aspect_ratio=increase,crop=2160:3840,zoompan=z='1+0.08*on/{frames}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':d={frames}:s=1080x1920:fps=30,setsar=1"
        else:
            filters=f'setpts={length/media_duration(source)}*PTS,scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30,tpad=stop_mode=clone:stop_duration=1'
        inputs=['-i',source.name]+(['-i',audio.name] if voice else [])
        audio_flags=['-map','1:a:0','-af',f'atempo={speed},apad,loudnorm=I=-16:TP=-1.5:LRA=11','-c:a','aac','-b:a','192k','-ar','48000','-ac','2'] if voice else ['-an']
        temporary=directory/f'cut-{sid}.part.mp4'
        run_ffmpeg(['-filter_threads',str(threads),*inputs,'-map','0:v:0','-vf',filters,*audio_flags,'-t',str(length),'-c:v','libx264','-preset',preset,'-crf',crf,'-pix_fmt','yuv420p','-threads',str(threads),temporary.name],directory)
        temporary.replace(final)
        stamp.write_text(json.dumps({'signature':signature,'bytes':final.stat().st_size}),encoding='utf-8')
        return {'scene':sid,'reused':False}

    with ThreadPoolExecutor(max_workers=resources['render_workers'],thread_name_prefix='local-editor') as pool:
        cut_results=list(pool.map(cut,zip(scenes,lengths)))
    progress('render','running',output={'scene_cuts':cut_results,'resources':resources})
    progress('captions','running' if subtitles else 'skipped')
    offset=0.;captions=[]
    for scene,duration,length in zip(scenes,durations,lengths):
        words=scene['narration'].split();chunks=[' '.join(words[i:i+7]) for i in range(0,len(words),7)]
        for i,chunk in enumerate(chunks):
            captions.append(f'{len(captions)+1}\n{timestamp(offset+duration/speed*i/len(chunks))} --> {timestamp(offset+duration/speed*(i+1)/len(chunks))}\n{chunk}\n')
        scene['start'],scene['end']=round(offset,3),round(offset+length,3);offset+=length
    if subtitles:(directory/'captions.srt').write_text('\n'.join(captions),encoding='utf-8')
    (directory/'concat.txt').write_text('\n'.join(f"file 'cut-{s['id']}.mp4'" for s in scenes),encoding='utf-8')
    progress('captions','complete' if subtitles else 'skipped')
    destination=directory/'final.part.mp4'
    subtitle_filter=['-vf',"subtitles=captions.srt:force_style='FontName=Arial,FontSize=18,Alignment=2,MarginV=90,Outline=2'",'-c:v','libx264','-preset',preset,'-crf',crf,'-pix_fmt','yuv420p','-threads',str(threads),*(['-c:a','copy'] if voice else ['-an'])] if subtitles else ['-c','copy']
    run_ffmpeg(['-filter_threads',str(threads),'-f','concat','-safe','1','-i','concat.txt',*subtitle_filter,'-movflags','+faststart',destination.name],directory)
    actual=media_duration(destination)
    if not 14.8<=actual<=60.3:raise RuntimeError('Output duration failed validation; previous final video was preserved')
    progress('qa','running',input={'checks':['Full decode','Portrait format','Codec/audio','Sampled motion']})
    qa=delivery_qa(destination,voice)
    qa['motion_samples']=[{'scene':s['id'],**motion_sample(directory/f'scene-{s["id"]}.mp4')} for s in scenes] if prefer_video else []
    qa['human_checks_required']=['Narrative impact','Character face consistency','Anatomy and visual artifacts','Pronunciation','Caption accuracy and timing']
    qa['duration_matches_target']=abs(actual-target)<.35
    destination.replace(directory/'final.mp4')
    progress('qa','complete',output=qa)
    (directory/'render-report.json').write_text(json.dumps({'technical_qa':qa,'resources':resources,'scene_cuts':cut_results,'elapsed_seconds':round(time.monotonic()-started,2)},indent=2),encoding='utf-8')
    return {'type':'mp4','width':1080,'height':1920,'duration':actual,'narration_duration':sum(durations) if voice else 0,'voice':voice,'subtitles':subtitles,'visual_hold_seconds':max(0.,target-sum(durations)),'bytes':(directory/'final.mp4').stat().st_size,'caption_timing':'Phrase estimates inside measured scene audio; human alignment review required','visual_format':'video_clips' if prefer_video or not all(any((directory/f'scene-{s["id"]}.{ext}').is_file() for ext in ['jpg','png']) for s in scenes) else 'animated_images','technical_qa':qa,'resources':resources,'quality':quality,'local_render_seconds':round(time.monotonic()-started,2)}
