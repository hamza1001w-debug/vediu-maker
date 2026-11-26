"""Local production design and editorial checks; no API calls or invented research."""
import hashlib
import os
from pathlib import Path


DIRECTION_FIELDS = ['shot_size','camera_movement','subject_action','location','lighting','emotion','continuity']
DIRECTION_SCHEMA = {'type':'object','properties':{name:{'type':'string'} for name in DIRECTION_FIELDS},'required':DIRECTION_FIELDS,'additionalProperties':False}


def cpu_profile():
    cores=os.cpu_count() or 2
    workers=max(1,min(3,int(os.getenv('LOCAL_RENDER_WORKERS') or max(1,cores//4))))
    threads=max(1,min(16,int(os.getenv('FFMPEG_THREADS') or max(1,cores//workers))))
    # Keep the total render threads within the available CPU allocation.
    workers=min(workers,cores)
    threads=min(threads,max(1,cores//workers))
    return {'logical_cores':cores,'render_workers':workers,'threads_per_worker':threads,'provider_workers':2}


def production_brief(topic,duration,options,character):
    count=options.get('scene_count',3)
    return {
        'version':1,'concept':topic,'genre':'Original fictional motivational micro-story',
        'audience':'General short-form audience','language':options.get('language','ur'),
        'target_duration_seconds':duration,'aspect_ratio':'9:16','scene_count':count,
        'target_narration_words':round(duration*(2.15 if options.get('language')=='en' else 1.9)),
        'story_structure':['Immediate visual hook','Specific obstacle','Visible decision and action','Earned payoff'],
        'visual_format':options.get('visual_mode','animated_images'),
        'style':'Photorealistic cinematic storytelling; restrained performances, motivated light, natural skin texture',
        'character_bible':{'name':character.get('name','Ayaan'),'identity':character['description'],'wardrobe_lock':True,'age_lock':True,'identity_control':'Prompt guidance only; no reference-image identity lock'},
        'continuity_rules':['Same protagonist name, age, face description and wardrobe across scenes','Progress location, body position and action logically','Use one principal action and one coherent camera move per shot','Keep left/right movement consistent across adjoining shots'],
        'composition':'Portrait composition with face and hands inside safe crop; reserve lower 18% for optional captions',
        'avoid':['Unmotivated angle changes','Plastic skin and oversharpening','Deformed hands and duplicated limbs','Random text, logos and watermarks','Static slideshow behavior in motion mode','Unlicensed music or fabricated true-story claims'],
        'delivery':{'width':1080,'height':1920,'fps':30,'voice':options.get('voice',True),'subtitles':options.get('subtitles',True),'caption_alignment':'Phrase estimates, not word-level alignment','music':'Not added; no licensed soundtrack supplied'},
        'resources':cpu_profile(),'research':'Local production planning only; no external fact research performed',
    }


def enrich_scenes(scenes,brief):
    count=len(scenes)
    for index,scene in enumerate(scenes):
        scene.setdefault('direction',{})
        if not isinstance(scene['direction'],dict):scene['direction']={}
        defaults={
            'shot_size':'Medium close-up' if index in [0,count-1] else 'Medium-wide environmental shot',
            'camera_movement':'One smooth, restrained camera movement motivated by the subject action',
            'subject_action':scene['prompt'],
            'location':'Follow the scene location and continue the established geography',
            'lighting':'Motivated natural light, coherent direction and color temperature',
            'emotion':'A visible emotional progression, conveyed through restrained expression and posture',
            'continuity':'Preserve protagonist identity, clothing, screen direction and action continuity',
        }
        scene['direction']={key:scene['direction'].get(key) or value for key,value in defaults.items()}
        scene['shot_plan']={
            'planned_start':round(index*brief['target_duration_seconds']/count,3),
            'planned_end':round((index+1)*brief['target_duration_seconds']/count,3),
            'narration_words':len(scene['narration'].split()),
            'character_name':brief['character_bible']['name'],
            'lens_guidance':'Natural 35–50mm perspective, no extreme wide-angle facial distortion',
            'transition':'Cut on the completed action; match movement into the next shot' if index<count-1 else 'Hold the earned emotional payoff',
            'direction_source':'Provider fields where available, otherwise local production defaults',
        }
    return scenes


def review_story(scenes,brief):
    words=sum(len(s['narration'].split()) for s in scenes)
    target=brief['target_narration_words']
    warnings=[]
    if words<target*.7:warnings.append('Narration is shorter than the planning target; local visual holds may be needed.')
    if words>target*1.35:warnings.append('Narration may run long. Review pacing before approving a billable regeneration.')
    if any(len(s['prompt'].split())<15 for s in scenes):warnings.append('One or more scene prompts are brief; local director guidance will supplement them.')
    return {'checks':{'nonempty_narration':all(bool(s['narration'].strip()) for s in scenes),'scene_count_matches':len(scenes)==brief['scene_count'],'direction_fields_present':all(all(s['direction'].get(k) for k in DIRECTION_FIELDS) for s in scenes)},'narration_words':words,'target_words':target,'warnings':warnings,'scope':'Local structural and pacing checks, not an AI or human judgement of artistic quality'}


def visual_prompt(scene,brief,motion=False):
    d=scene.get('direction',{})
    mode='Continuous photorealistic live-action movement, never a still image, freeze frame or slideshow.' if motion else 'A photorealistic cinematic still with a clear focal point and layered composition.'
    return '\n'.join([
        f"Original fictional protagonist: {brief['character_bible']['name']}. {brief['character_bible']['identity']}",
        'Scene intent: '+scene['prompt'],
        *[key.replace('_',' ').title()+': '+str(d[key]) for key in DIRECTION_FIELDS if d.get(key)],
        mode,brief['composition'],
        'Natural anatomy, realistic skin and fabric, coherent exposure and depth. No text, logos, watermarks, duplicated people or extra limbs.',
        'No spoken dialogue in the visual clip; narration is mixed separately.' if motion else '',
    ])


def asset_manifest(directory):
    items=[]
    for path in sorted(Path(directory).glob('*')):
        if path.is_file() and path.name.startswith(('scene-','voice-')) and path.suffix in ['.jpg','.png','.mp4','.mp3']:
            items.append({'name':path.name,'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()})
    return items
