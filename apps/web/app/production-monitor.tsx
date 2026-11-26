'use client';
import {useEffect,useRef,useState} from 'react';

import type {MonitoredRun} from './studio-types';
export type {MonitoredRun} from './studio-types';
const stages=[
 {key:'script',name:'Story',detail:'Grok · script & direction',symbol:'✳',x:30,y:180},
 {key:'translation',name:'Translation',detail:'Optional language pass',symbol:'Aa',x:245,y:180},
 {key:'visuals',name:'Visuals',detail:'xAI · scene generation',symbol:'▧',x:465,y:55},
 {key:'voice',name:'Voice',detail:'xAI · scene narration',symbol:'≋',x:465,y:305},
 {key:'captions',name:'Captions',detail:'Local · timed subtitles',symbol:'Cc',x:685,y:180},
 {key:'render',name:'Editing',detail:'FFmpeg · final assembly',symbol:'▷',x:900,y:180},
 {key:'review',name:'Review',detail:'Your approval required',symbol:'✓',x:1115,y:180},
 {key:'publish',name:'Publish',detail:'n8n · platform delivery',symbol:'↗',x:1330,y:180},
];
const activeStatuses=['queued','writing','generating','rendering','dispatching'];
export function nodeState(run:MonitoredRun|undefined,key:string){
 if(!run)return 'idle';
 if(key==='publish'){
  if(run.status==='published')return 'complete';
  if(['dispatch_failed','publish_partial'].includes(run.status))return 'failed';
  if(['dispatching','dispatched'].includes(run.status))return 'running';
  if(run.status==='scheduled')return 'scheduled';
  if(run.options?.output==='images')return 'skipped';
 }
 if(['idea','planning','script_review','character','qa'].includes(key)&&!run.nodes?.[key]&&run.scenes.length)return 'not_recorded';
 const stored=run.nodes?.[key]?.status;
 if(stored)return stored==='running'&&['interrupted','paused','cancelled'].includes(run.status)?'paused':stored;
 if(key==='translation'&&!run.options?.translate)return 'skipped';
 if(key==='voice'&&run.options?.voice===false)return 'skipped';
 if(key==='captions'&&(run.options?.subtitles===false||run.options?.output==='images'))return 'skipped';
 if(key==='render'&&run.options?.output==='images')return 'skipped';
 if(key==='script'&&run.scenes.length)return 'complete';
 if(key==='review'&&['approved','scheduled','published'].includes(run.status))return 'complete';
 return 'waiting';
}
const stateLabel=(state:string)=>state.charAt(0).toUpperCase()+state.slice(1);

export function ProductionOverview({runs,connected,onCreate,onInspect}:{runs:MonitoredRun[];connected:boolean;onCreate:()=>void;onInspect:(id:string)=>void}){
 const active=runs.filter(r=>activeStatuses.includes(r.status));
 const attention=runs.filter(r=>['failed','interrupted','dispatch_failed','publish_partial'].includes(r.status));
 const ready=runs.filter(r=>['review','images_ready','approved'].includes(r.status));
 const focus=active[0]||attention[0]||runs[0];
 const working=focus?stages.filter(s=>nodeState(focus,s.key)==='running'):[];
 return <div className="operations-summary"><section className="operation-panel"><div className="operation-label"><span className="operation-light"/> LIVE PRODUCTION <span className="operation-tag">{active.length?'RUNNING':'IDLE'}</span></div><h2>{working.length?working.map(s=>s.name).join(' + ')+' in progress':active.length?'Preparing production':'No production running'}</h2><p>{focus?focus.title:'Start a production to track your agents here.'}</p><button onClick={()=>focus?onInspect(focus.id):onCreate()}>{focus?'Inspect production':'New production'} <span>&rarr;</span></button></section><section className={'operation-panel '+(attention.length?'has-attention':'')}><div className="operation-label">REQUIRES ATTENTION <span className="operation-tag">{String(attention.length).padStart(2,'0')}</span></div><h2>{attention.length?`${attention.length} production${attention.length===1?'':'s'} to inspect`:'All clear'}</h2><p>{attention.length?'Inspect errors and saved checkpoints before resuming.':'Failed and interrupted runs will appear here.'}</p>{attention[0]&&<button onClick={()=>onInspect(attention[0].id)}>Review issues <span>&rarr;</span></button>}</section><section className="operation-panel"><div className="operation-label">REVIEW & DELIVERY <span className="operation-tag">{String(ready.length).padStart(2,'0')}</span></div><h2>{ready.length?`${ready.length} creation${ready.length===1?'':'s'} ready`:'Nothing awaiting review'}</h2><p><span className={connected?'online-dot':'offline-dot'}/> {connected?'Production service connected':'Production service disconnected'}</p>{ready[0]&&<button onClick={()=>onInspect(ready[0].id)}>Open output <span>&rarr;</span></button>}</section></div>;

}


