"""Create selective regeneration revisions; original assets and usage are immutable."""
import copy
import json
import shutil
import uuid
from pathlib import Path
import telemetry

def regeneration(studio,video_id,action,body):
    parent=studio.get(video_id)
    if parent['status'] not in ['review','approved','images_ready','draft','changes_requested','rejected','failed','interrupted','paused','cancelled']:
        raise ValueError('Stop the active production before regeneration')
    key=body.get('node')
    if key not in ['script','visuals','voice','captions','render']:raise ValueError('Select script, visuals, voice, captions or render')
    scenes=body.get('scenes') or [s['id'] for s in parent['scenes']]
    available={s['id'] for s in parent['scenes']}
    if not isinstance(scenes,list) or any(type(s) is not int or s not in available for s in scenes):raise ValueError('Invalid scene selection')
    if key!='script' and not scenes:raise ValueError('No existing scene checkpoints')
    if key=='voice' and not parent.get('options',{}).get('voice',True):raise ValueError('Voice is disabled in this production')
    if key=='captions' and not parent.get('options',{}).get('subtitles',True):raise ValueError('Subtitles are disabled in this production')
    values={'topic':parent['topic'],'duration':parent['duration'],**parent.get('options',{})}
    selection={'video_id':video_id,'node':key,'scenes':sorted(set(scenes))}
    if action=='regenerate_estimate':return telemetry.quote(studio.store,values,selection)
    with studio.store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        rows=[json.loads(r[0]) for r in db.execute('SELECT payload FROM videos')]
        if any(v['status'] in ['queued','writing','generating','rendering'] for v in rows):raise ValueError('A production is already active')
        q=telemetry.consume_quote(studio.store,db,{**values,**body},'regenerate',video_id)
        if q['regenerate']!=selection:raise ValueError('Scene selection changed; request a new estimate')
        revision=copy.deepcopy(parent)
        revision.update(id=uuid.uuid4().hex,execution_id=uuid.uuid4().hex,parent_id=video_id,revision=parent.get('revision',0)+1,created_at=telemetry.now(),status='queued',error=None,render=None,schedule=None,budget_approval=q)
        for field in ['approved_at','approved_sha256','receipts','assets']:revision.pop(field,None)
        directory=studio.root/revision['id'];directory.mkdir()
        try:
            if key=='script':
                revision['scenes']=[];revision['nodes']={}
                for field in ['script_submission','translation_submission','translation_complete']:revision.pop(field,None)
            else:
                for file in (studio.root/video_id).iterdir():
                    if file.is_file() and (file.name.startswith('voice-') or file.name.startswith('scene-')):
                        sid=int(file.stem.split('-')[1])
                        if sid in scenes and (key=='visuals' and file.name.startswith('scene-') or key=='voice' and file.name.startswith('voice-')):continue
                        shutil.copy2(file,directory/file.name)
                for scene in revision['scenes']:
                    if scene['id'] in scenes and key in ['visuals','voice']:
                        scene['status']='pending'
                        for field in (['image_submission','video_submission','video_request_id'] if key=='visuals' else ['voice_submission']):scene.pop(field,None)
                        revision['nodes'].pop(f'{"visual" if key=="visuals" else "voice"}-{scene["id"]}',None)
                for node in [key,'render','captions','qa','review','publish']:
                    revision['nodes'].pop(node,None)
            studio.store.save(db,revision,'regeneration_approved')
        except Exception:
            # Keep files for diagnosis; the transaction rolls back so no worker sees the revision.
            raise
    studio.jobs.put(revision['id'])
    return revision
