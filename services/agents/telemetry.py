"""SQLite execution journal, explicit quote approval and conservative request reservations.

No provider balance is inferred. Unknown charges retain their approved reservation.
Request ceilings are operator-configured estimates, not provider-enforced billing caps.
"""
import hashlib
import json
import math
import os
import re
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from pathlib import Path

CONTEXT = ContextVar('execution_context', default=None)

class WorkflowPaused(RuntimeError): pass

def now(): return datetime.now(timezone.utc).isoformat()

def clean(value):
    text = str(value)
    for key, secret in os.environ.items():
        if any(part in key for part in ['KEY', 'TOKEN', 'SECRET']) and len(secret) >= 6:
            text = text.replace(secret, '[redacted]')
    return re.sub(r'Bearer\s+\S+|sk-[\w-]+', '[redacted]', text)[:2000]

def initialize(db):
    db.executescript('''
      CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), payload TEXT NOT NULL);
      CREATE TABLE IF NOT EXISTS quotes (id TEXT PRIMARY KEY, fingerprint TEXT NOT NULL, payload TEXT NOT NULL, expires REAL NOT NULL, consumed INTEGER NOT NULL DEFAULT 0);
      CREATE TABLE IF NOT EXISTS usage_records (id TEXT PRIMARY KEY, video_id TEXT NOT NULL, execution_id TEXT NOT NULL, node TEXT NOT NULL, provider TEXT NOT NULL, model TEXT NOT NULL, operation TEXT NOT NULL, state TEXT NOT NULL, reserved REAL NOT NULL, actual REAL, input_tokens INTEGER, output_tokens INTEGER, credits REAL, created_at TEXT NOT NULL, completed_at TEXT, request_id TEXT);
      CREATE INDEX IF NOT EXISTS usage_video ON usage_records(video_id);
      CREATE TABLE IF NOT EXISTS execution_history (id INTEGER PRIMARY KEY, video_id TEXT NOT NULL, execution_id TEXT NOT NULL, node TEXT NOT NULL, kind TEXT NOT NULL, payload TEXT NOT NULL, created_at TEXT NOT NULL);
      CREATE INDEX IF NOT EXISTS history_video ON execution_history(video_id,id);
    ''')

def settings(store, db=None):
    if db is None:
        with store.db() as connection: return settings(store, connection)
    row = db.execute('SELECT payload FROM settings WHERE id=1').fetchone()
    return json.loads(row[0]) if row else {'daily_limit_usd':None,'monthly_limit_usd':None,'per_run_limit_usd':None,'rates':{}}

def configure(store, body):
    result = {}
    for key in ['daily_limit_usd','monthly_limit_usd','per_run_limit_usd']:
        value = body.get(key)
        if value is not None and (type(value) not in [int,float] or not math.isfinite(value) or value <= 0): raise ValueError('Limits must be positive USD amounts')
        result[key] = value
    rates = body.get('rates', {})
    if not isinstance(rates, dict) or len(rates)>30: raise ValueError('Invalid model rates')
    result['rates'] = {}
    for model, rate in rates.items():
        if not isinstance(model,str) or len(model)>150 or not isinstance(rate,dict): raise ValueError('Invalid model rate')
        ceiling = rate.get('request_ceiling_usd')
        if type(ceiling) not in [int,float] or not math.isfinite(ceiling) or ceiling <= 0: raise ValueError('Each model needs a positive request_ceiling_usd')
        result['rates'][model] = {'request_ceiling_usd':ceiling}
    with store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('INSERT INTO settings VALUES(1,?) ON CONFLICT(id) DO UPDATE SET payload=excluded.payload',(json.dumps(result),))
        db.execute('UPDATE quotes SET consumed=1 WHERE consumed=0')
        db.execute('INSERT INTO events(video_id,kind,created_at) VALUES(?,?,?)',('', 'budget_settings_updated',now()))
    return result

def models():
    return {'script_xai':os.getenv('XAI_SCRIPT_MODEL') or 'grok-4.7',
            'script_openai':os.getenv('OPENAI_SCRIPT_MODEL') or '',
            'visual_image':os.getenv('XAI_IMAGE_MODEL') or 'grok-imagine-image-2.0',
            'visual_video':os.getenv('XAI_VIDEO_MODEL') or 'grok-imagine-video-1.5-lite',
            'voice':os.getenv('XAI_TTS_MODEL') or 'xai-tts'}

def model_choices():
    current=models()
    return {key:list(dict.fromkeys(filter(None, [current[default],*[v.strip() for v in os.getenv(variable,'').split(',')]]))) for key,default,variable in [('script_xai','script_xai','XAI_SCRIPT_MODELS'),('script_openai','script_openai','OPENAI_SCRIPT_MODELS'),('visual_image','visual_image','XAI_IMAGE_MODELS'),('visual_video','visual_video','XAI_VIDEO_MODELS')]}

def ceiling(config,provider,model,quality='standard'):
    return config['rates'].get(f'{provider}:{model}:{quality}',config['rates'].get(f'{provider}:{model}',{})).get('request_ceiling_usd')

def normalized(body):
    from workflow import options_from_request
    options = options_from_request({'visual_mode':'generated_video', **body})
    configured=models()
    options['script_model']=options['script_model'] or configured['script_openai' if options['script_provider']=='OpenAI' else 'script_xai']
    options['visual_model']=options['visual_model'] or configured['visual_video' if options['visual_mode']=='generated_video' else 'visual_image']
    topic, duration = body.get('topic'),body.get('duration',30)
    if not isinstance(topic,str) or len(topic.strip())<3: raise ValueError('Production brief must contain at least 3 characters')
    if type(duration) is not int or duration not in [15,30,45,60]: raise ValueError('Choose 15, 30, 45 or 60 seconds')
    return {'topic':topic.strip(),'duration':duration,**options}

def fingerprint(body): return hashlib.sha256(json.dumps(normalized(body),sort_keys=True).encode()).hexdigest()

def totals(db, where='', args=()):
    rows = db.execute('SELECT actual,reserved,state FROM usage_records '+where,args).fetchall()
    return {'actual_usd':round(sum(r[0] or 0 for r in rows),10),
            'committed_usd':round(sum(r[0] if r[0] is not None else r[1] for r in rows),10),
            'unreported_requests':sum(r[0] is None for r in rows),'requests':len(rows)}

def quote(store, body, regenerate=None):
    config = settings(store)
    values = normalized(body)
    m = models(); script = values['script_provider']; count = values['scene_count']
    script_model = values['script_model'] or m['script_openai' if script=='OpenAI' else 'script_xai']
    operations = [('script',script,script_model,1)]
    if values['translate']: operations.append(('translation','xAI',m['script_xai'],1))
    operations += [('visuals','xAI',values['visual_model'] or m['visual_video' if values['visual_mode']=='generated_video' else 'visual_image'],count)]
    if values['voice']: operations.append(('voice','xAI',m['voice'],count))
    if regenerate:
        key, scenes = regenerate['node'],regenerate['scenes']
        if key!='script':
            source=next((v for v in store.all() if v['id']==regenerate['video_id']),None)
            if not source:raise LookupError('Production not found')
            directory=Path(store.path).parent/'media'/source['id']
            ids=[s['id'] for s in source['scenes']]
            visual_extensions=['mp4'] if values['visual_mode']=='generated_video' else ['png','jpg']
            visual_count=sum((key=='visuals' and sid in scenes) or not any((directory/f'scene-{sid}.{ext}').is_file() for ext in visual_extensions) for sid in ids)
            voice_count=sum((key=='voice' and sid in scenes) or not (directory/f'voice-{sid}.mp3').is_file() for sid in ids) if values['voice'] else 0
            if key in ['render','captions'] and (visual_count or voice_count):raise ValueError('Local editing requires all source assets. Select a generation step to estimate missing assets first.')
            operations=[(k,p,m,visual_count if k=='visuals' else voice_count) for k,p,m,n in operations if k in ['visuals','voice'] and (visual_count if k=='visuals' else voice_count)]
    rows=[]; missing=[]
    for node,provider,model,n in operations:
        rate=ceiling(config,provider,model,values['quality'])
        if rate is None: missing.append(f'{provider}:{model}')
        rows.append({'node':node,'provider':provider,'model':model,'requests':n,'estimate_usd':round(rate*n,8) if rate is not None else None})
    total = round(sum(row['estimate_usd'] or 0 for row in rows),8) if not missing else None
    with store.db() as db:
        month = totals(db,'WHERE created_at>=?',(now()[:7]+'-01',))
        day = totals(db,'WHERE created_at>=?',(now()[:10],))
    remaining = min((config[k]-s['committed_usd'] for k,s in [('monthly_limit_usd',month),('daily_limit_usd',day)] if config[k] is not None), default=None)
    allocation_note=None
    if missing and values.get('budget_mode')=='allowance' and remaining is not None and config['per_run_limit_usd'] is not None:
        available=max(0,min(remaining,config['per_run_limit_usd']))
        known=sum(row['estimate_usd'] or 0 for row in rows)
        requests=sum(row['requests'] for row in rows if row['estimate_usd'] is None)
        allocation=math.floor(max(0,available-known)/requests*1e8)/1e8 if requests else 0
        if allocation>0:
            for row in rows:
                if row['estimate_usd'] is None:
                    row['allowance_per_request_usd']=allocation
                    row['estimate_usd']=round(allocation*row['requests'],8)
            total=round(sum(row['estimate_usd'] for row in rows),8)
            missing=[]
            allocation_note='These amounts allocate your saved application budget; they are not provider price estimates. Actual provider charges can exceed an allowance. Already accepted requests may still incur charges; subsequent requests pause when application limits are reached.'
    warnings=[]
    if missing:warnings.append('Configure request ceilings for: '+', '.join(missing))
    if any(config[k] is None for k in ['daily_limit_usd','monthly_limit_usd','per_run_limit_usd']): warnings.append('Configure daily, monthly and per-production application limits before approval.')
    if total is not None and (remaining is not None and total>remaining or config['per_run_limit_usd'] is not None and total>config['per_run_limit_usd']):warnings.append('Estimate exceeds application budget.')
    if values['script_provider']=='OpenAI' and not (os.getenv('OPENAI_API_KEY') and script_model):warnings.append('Configure OPENAI_API_KEY and OPENAI_SCRIPT_MODEL on the backend.')
    result={'id':uuid.uuid4().hex,'budget_mode':values.get('budget_mode','configured'),'allocation_note':allocation_note,'rows':rows,'estimated_usd':total,'remaining_budget_usd':remaining,'expected_remaining_usd':round(remaining-total,8) if remaining is not None and total is not None else None,'warnings':warnings,'approvable':not warnings,'expires_at':time.time()+900,'kind':'regenerate' if regenerate else 'create','regenerate':regenerate,'settings_fingerprint':hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest()}
    with store.db() as db: db.execute('INSERT INTO quotes(id,fingerprint,payload,expires) VALUES(?,?,?,?)',(result['id'],fingerprint(body),json.dumps(result),result['expires_at']))
    return result

def consume_quote(store, db, body, kind='create', video_id=None):
    if body.get('confirm_paid') is not True: raise ValueError('Approve the paid estimate before generation')
    row=db.execute('SELECT * FROM quotes WHERE id=?',(body.get('quote_id',''),)).fetchone()
    if not row or row[4] or row[3]<time.time():raise ValueError('Estimate expired or already used. Request a new estimate.')
    q=json.loads(row[2])
    if not q['approvable'] or row[1]!=fingerprint(body) or q['kind']!=kind or kind=='regenerate' and q['regenerate']['video_id']!=video_id:raise ValueError('Estimate does not match this production')
    config=settings(store,db)
    if q['settings_fingerprint']!=hashlib.sha256(json.dumps(config,sort_keys=True).encode()).hexdigest():raise ValueError('Budget settings changed; obtain a new estimate')
    for period,limit in [(now()[:10],config['daily_limit_usd']),(now()[:7]+'-01',config['monthly_limit_usd'])]:
        if totals(db,'WHERE created_at>=?',(period,))['committed_usd']+q['estimated_usd']>limit:raise ValueError('Application budget no longer covers this estimate')
    db.execute('UPDATE quotes SET consumed=1 WHERE id=?',(q['id'],))
    return q

@contextmanager
def context(studio, video, node):
    token=CONTEXT.set((studio,video,node))
    try: yield
    finally:CONTEXT.reset(token)

def checkpoint_control(studio,video):
    current=studio.get(video['id'])
    if current['status'] in ['paused','cancelled']:raise WorkflowPaused(current['status'])
    approved=video.get('budget_approval',{}).get('estimated_usd')
    if approved is not None:
        with studio.store.db() as db:
            spent=totals(db,'WHERE video_id=? AND execution_id=?',(video['id'],video.get('execution_id',video['id'])))['committed_usd']
            if spent>approved+1e-8:raise WorkflowPaused('Reported charges exceeded the approved execution budget. Review usage before continuing.')
            config=settings(studio.store,db)
            for period,limit in [(now()[:10],config['daily_limit_usd']),(now()[:7]+'-01',config['monthly_limit_usd'])]:
                if limit is not None and totals(db,'WHERE created_at>=?',(period,))['committed_usd']>limit+1e-8:raise WorkflowPaused('Application spending limit exceeded by reported charges')

def reserve(studio,video,node,provider,model,operation):
    checkpoint_control(studio,video)
    with studio.store.db() as db:
        db.execute('BEGIN IMMEDIATE')
        config=settings(studio.store,db)
        request_ceiling=ceiling(config,provider,model,video.get('options',{}).get('quality','standard'))
        if request_ceiling is None and video.get('budget_approval',{}).get('budget_mode')=='allowance':
            aggregate='visuals' if node.startswith('visual-') else 'voice' if node.startswith('voice-') else node
            row=next((r for r in video['budget_approval']['rows'] if r['node']==aggregate and r['provider']==provider and r['model']==model),None)
            if row:request_ceiling=row.get('allowance_per_request_usd')
        approved=video.get('budget_approval',{}).get('estimated_usd')
        if request_ceiling is None or approved is None:raise WorkflowPaused('A matching approved estimate and request ceiling are required before paid calls')
        spent=totals(db,'WHERE video_id=? AND execution_id=?',(video['id'],video.get('execution_id',video['id'])))['committed_usd']
        if spent+request_ceiling>approved+1e-8:raise WorkflowPaused('Approved production budget would be exceeded. Review usage and approve a new estimate.')
        for period,limit in [(now()[:10],config['daily_limit_usd']),(now()[:7]+'-01',config['monthly_limit_usd'])]:
            if limit is None or totals(db,'WHERE created_at>=?',(period,))['committed_usd']+request_ceiling>limit+1e-8:raise WorkflowPaused('Application spending limit reached')
        uid=uuid.uuid4().hex
        db.execute('INSERT INTO usage_records(id,video_id,execution_id,node,provider,model,operation,state,reserved,created_at) VALUES(?,?,?,?,?,?,?,?,?,?)',(uid,video['id'],video.get('execution_id',video['id']),node,provider,model,operation,'submitted',request_ceiling,now()))
        db.execute('INSERT INTO execution_history(video_id,execution_id,node,kind,payload,created_at) VALUES(?,?,?,?,?,?)',(video['id'],video.get('execution_id',video['id']),node,'api_request_submitted',json.dumps({'provider':provider,'model':model,'reserved_usd':request_ceiling,'usage_id':uid}),now()))
        db.execute('INSERT INTO events(video_id,kind,created_at) VALUES(?,?,?)',(video['id'],'api_request_submitted',now()))
    return uid

def settle(store,uid,result=None,error=None):
    usage=result.get('usage',{}) if isinstance(result,dict) else {}
    ticks=usage.get('cost_in_usd_ticks')
    actual=ticks/1e10 if type(ticks) in [int,float] and ticks>=0 else None
    def number(*keys):
        for key in keys:
            value=usage.get(key)
            if type(value) in [int,float] and value>=0:return value
        return None
    with store.db() as db:
        request_id=(result.get('id') or result.get('request_id')) if isinstance(result,dict) else None
        db.execute('UPDATE usage_records SET state=?,actual=COALESCE(?,actual),input_tokens=COALESCE(?,input_tokens),output_tokens=COALESCE(?,output_tokens),credits=COALESCE(?,credits),completed_at=?,request_id=COALESCE(?,request_id) WHERE id=?',('uncertain' if error else 'completed',actual,number('prompt_tokens','input_tokens'),number('completion_tokens','output_tokens'),number('credits'),now(),str(request_id)[:200] if request_id else None,uid))
        row=db.execute('SELECT video_id FROM usage_records WHERE id=?',(uid,)).fetchone()
        record=db.execute('SELECT video_id,execution_id,node FROM usage_records WHERE id=?',(uid,)).fetchone()
        db.execute('INSERT INTO execution_history(video_id,execution_id,node,kind,payload,created_at) VALUES(?,?,?,?,?,?)',(*record,'api_usage_recorded',json.dumps({'actual_usd':actual,'input_tokens':number('prompt_tokens','input_tokens'),'output_tokens':number('completion_tokens','output_tokens'),'state':'uncertain' if error else 'completed'}),now()))
        db.execute('INSERT INTO events(video_id,kind,created_at) VALUES(?,?,?)',(row[0],'api_usage_recorded',now()))

def dashboard(store):
    config=settings(store)
    with store.db() as db:
        records=[dict(zip([c[0] for c in cursor.description],r)) for cursor in [db.execute('SELECT * FROM usage_records ORDER BY created_at DESC LIMIT 1000')] for r in cursor.fetchall()]
        month=totals(db,'WHERE created_at>=?',(now()[:7]+'-01',));day=totals(db,'WHERE created_at>=?',(now()[:10],))
        video_totals={r[0]:totals(db,'WHERE video_id=?',(r[0],)) for r in db.execute('SELECT DISTINCT video_id FROM usage_records').fetchall()}
        provider_totals=[]
        for provider,model in db.execute('SELECT DISTINCT provider,model FROM usage_records').fetchall():
            info=totals(db,'WHERE provider=? AND model=?',(provider,model))
            tokens=db.execute('SELECT SUM(input_tokens),SUM(output_tokens),SUM(credits) FROM usage_records WHERE provider=? AND model=?',(provider,model)).fetchone()
            provider_totals.append({'provider':provider,'model':model,**info,'input_tokens':tokens[0],'output_tokens':tokens[1],'credits':tokens[2]})
    return {'settings':config,'models':models(),'model_choices':model_choices(),'records':records,'video_totals':video_totals,'provider_totals':provider_totals,'month':month,'day':day,'provider_balances':{'OpenAI':None,'xAI':None,'Meta':None},'account_balance_note':'Provider balances are not exposed by these integrations. Application limits are not provider credits.','period_timezone':'UTC','cost_note':'Actual = provider-reported USD. Unreported or uncertain requests retain the configured estimate; older untracked calls are not zero-cost.'}

def history(store,video_id):
    with store.db() as db:
        return [{'id':r[0],'video_id':r[1],'execution_id':r[2],'node':r[3],'kind':r[4],'data':json.loads(r[5]),'created_at':r[6]} for r in db.execute('SELECT * FROM execution_history WHERE video_id=? ORDER BY id DESC LIMIT 300',(video_id,))]
