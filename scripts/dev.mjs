import {spawn,spawnSync} from 'node:child_process';
import {existsSync} from 'node:fs';
if(existsSync('.env'))process.loadEnvFile('.env');
const children = [];
function run(command,args,env={}) {
  const child=spawn(command,args,{stdio:'inherit',env:{...process.env,...env},shell:false});
  children.push(child);
  child.on('exit',code=>{if(code) { console.error(`${command} exited with ${code}`);stop(code); }});
}
let stopping=false;
function stop(code=0){if(stopping)return;stopping=true;for(const child of children)child.kill();process.exitCode=code;}
process.on('SIGINT',()=>stop());process.on('SIGTERM',()=>stop());
const build=spawnSync(process.execPath,['node_modules/typescript/bin/tsc','--project','apps/api/tsconfig.json'],{stdio:'inherit'});
if(build.status!==0)process.exit(build.status||1);
if(!process.env.AGENT_URL)run(existsSync('.venv/Scripts/python.exe')?'.venv/Scripts/python.exe':existsSync('.venv/bin/python')?'.venv/bin/python':'python',['services/agents/server.py']);
run(process.execPath,['apps/api/dist/main.js']);
run(process.execPath,['node_modules/next/dist/bin/next','dev','apps/web','--hostname','127.0.0.1','--port',process.env.WEB_PORT||'3000']);
