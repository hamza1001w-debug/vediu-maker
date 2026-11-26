const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const ts=require('typescript');
const React=require('react');
const {renderToStaticMarkup}=require('react-dom/server');
for(const extension of ['.tsx','.ts'])require.extensions[extension]=(module,file)=>module._compile(ts.transpileModule(fs.readFileSync(file,'utf8'),{compilerOptions:{module:ts.ModuleKind.CommonJS,jsx:ts.JsxEmit.ReactJSX}}).outputText,file);
const css=fs.readFileSync(path.resolve(__dirname,'../apps/web/app/desktop.css'),'utf8');
const luminance=hex=>hex.match(/[0-9a-f]{2}/gi).map(channel=>parseInt(channel,16)/255).map(n=>n<=.04045?n/12.92:((n+.055)/1.055)**2.4).reduce((sum,n,i)=>sum+n*[.2126,.7152,.0722][i],0);
function contrast(a,b){const values=[luminance(a),luminance(b)].sort((a,b)=>b-a);return (values[0]+.05)/(values[1]+.05)}
for(const theme of ['dark','light']){
 const block=css.match(new RegExp('html\\[data-theme="'+theme+'"\\]\\s*\\{([^}]+)'))[1];
 const values=Object.fromEntries([...block.matchAll(/--([\w-]+):\s*(#[\da-f]{6});/gi)].map(match=>[match[1],match[2]]));
 for(const surface of ['bg','surface','surface-raised','surface-hover','surface-muted','input','canvas']){
  for(const color of ['text','secondary','muted'])assert.ok(contrast(values[color],values[surface])>=4.5,`${theme}: ${color} on ${surface} has insufficient contrast (${contrast(values[color],values[surface]).toFixed(2)})`);
 }
 for(const state of ['success','warning','danger','purple'])assert.ok(contrast(values[state],values[state+'-bg'])>=4.5,`${theme}: ${state} badge contrast`);
 assert.ok(contrast(values['on-accent'],values.accent)>=4.5,`${theme}: primary button contrast`);
}
const {BillingDashboard}=require('../apps/web/app/billing-dashboard.tsx');
const records=Array.from({length:1000},(_,i)=>({id:String(i),video_id:'a'.repeat(32),execution_id:'b'.repeat(32),node:'script',provider:'xAI',model:'test-model',state:'completed',reserved:1,actual:null,input_tokens:null,output_tokens:null,credits:null,created_at:'2026-11-12T00:00:00Z'}));
const metric={actual_usd:0,committed_usd:1000,unreported_requests:1000,requests:1000};
const billing={records,models:{},settings:{rates:{},daily_limit_usd:100,monthly_limit_usd:1000,per_run_limit_usd:10},day:metric,month:metric,cost_note:'Test fixture',account_balance_note:'No balances',period_timezone:'UTC'};
const ledger=renderToStaticMarkup(React.createElement(BillingDashboard,{billing,runs:[],onRefresh:()=>{},view:'Request ledger'}));
const ledgerSection=ledger.slice(ledger.indexOf('request-ledger-panel'));
assert.equal((ledgerSection.match(/<tr>/g)||[]).length,51,'Only fifty request rows plus a header should be mounted');
assert.match(ledgerSection,/page 1 of 20/);
const overview=renderToStaticMarkup(React.createElement(BillingDashboard,{billing,runs:[],onRefresh:()=>{},view:'Overview'}));
assert.ok(!overview.includes('request-ledger-panel'),'Overview must not mount the request ledger');
const {WorkspaceTabs}=require('../apps/web/app/workspace-navigation.tsx');
const tabs=renderToStaticMarkup(React.createElement(WorkspaceTabs,{items:['Details','Outputs','History'],value:'Outputs',onChange:()=>{},idPrefix:'agent-section',panelId:'agent-panel'}));
assert.match(tabs,/id="agent-section-1"[^>]+aria-selected="true"[^>]+aria-controls="agent-panel"[^>]+tabindex="0"/i);
console.log('Desktop checks passed: light/dark text and status contrast, paginated ledger, deferred table rendering and accessible section tabs.');
