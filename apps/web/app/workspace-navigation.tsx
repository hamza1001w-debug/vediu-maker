'use client';
import {useRef} from 'react';

export const workspacePages=[
 {name:'Editor',label:'Video editor',group:'PRODUCTION',icon:'film',description:'Edit your footage, manage character references and generate with a local model.',tabs:['Timeline','Character & dataset','Local model','Exports'],initial:'Timeline'},
 {name:'Workflow',label:'Workflow studio',group:'PRODUCTION',icon:'workflow',description:'Follow your agents, inspect outputs and manage production runs.',tabs:['Overview','Live workflow','Execution history'],initial:'Live workflow'},
 {name:'Video library',label:'Video library',group:'PRODUCTION',icon:'film',description:'Browse productions, review completed content and manage revisions.',tabs:['All productions','Awaiting review','Approved','Drafts & changes'],initial:'All productions'},
 {name:'Publishing',label:'Publishing',group:'PRODUCTION',icon:'clock',description:'Schedule approved videos and monitor platform delivery.',tabs:['Schedule','Queue'],initial:'Schedule'},
 {name:'Connections',label:'Connections',group:'WORKSPACE',icon:'plug',description:'Manage generation services and your publishing integrations.',tabs:['Services','Publishing automation'],initial:'Services'},
 {name:'Agent lab',label:'Agent lab',group:'WORKSPACE',icon:'brain',description:'Inspect agent capabilities, character direction and reviewed examples.',tabs:['Overview','Character','Training exports'],initial:'Overview'},
 {name:'Usage & budgets',label:'Usage & budgets',group:'MANAGEMENT',icon:'grid',description:'Review API charges, inspect requests and control application spending.',tabs:['Overview','Request ledger','Budget settings'],initial:'Overview'},
] as const;

export function WorkspaceTabs({items,value,onChange,idPrefix='page-section',panelId='workspace-panel'}:{idPrefix?:string;panelId?:string;items:readonly string[];value:string;onChange:(value:string)=>void}){
 const group=useRef<HTMLDivElement>(null);
 return <div className="workspace-tabs" role="tablist" aria-label={idPrefix==='page-section'?'Page sections':'Inspector sections'} ref={group}>{items.map((item,index)=><button key={item} role="tab" id={idPrefix+'-'+index} aria-selected={value===item} aria-controls={panelId} tabIndex={value===item?0:-1} onClick={()=>onChange(item)} onKeyDown={event=>{let next=index;if(event.key==='ArrowRight')next=(index+1)%items.length;else if(event.key==='ArrowLeft')next=(index-1+items.length)%items.length;else if(event.key==='Home')next=0;else if(event.key==='End')next=items.length-1;else return;event.preventDefault();onChange(items[next]);(group.current?.children[next] as HTMLButtonElement)?.focus()}}>{item}</button>)}</div>;
}
