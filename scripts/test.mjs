import {existsSync} from 'node:fs';
import {spawnSync} from 'node:child_process';
const python=existsSync('.venv/Scripts/python.exe')?'.venv/Scripts/python.exe':existsSync('.venv/bin/python')?'.venv/bin/python':'python';
const result=spawnSync(python,['-m','unittest','discover','-s','services/agents','-p','test_*.py'],{stdio:'inherit'});
process.exit(result.status??1);
