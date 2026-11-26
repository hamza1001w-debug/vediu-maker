"""Isolated, actual Qwen CPU inference. Downloads happen only in install mode."""
import json
import os
from pathlib import Path
import sys
sys.stdin.reconfigure(encoding='utf-8')
sys.stdout.reconfigure(encoding='utf-8')
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
os.environ['HF_HUB_DISABLE_XET']='1'
ROOT=Path(__file__).resolve().parents[2]
MODEL=ROOT/'data'/'models'/'qwen3-0.6b'

def install():
    from huggingface_hub import snapshot_download
    snapshot_download('Qwen/Qwen3-0.6B',local_dir=MODEL,allow_patterns=['*.json','*.safetensors','*.txt','*.jinja','LICENSE','README.md'])
    # Verify loadability before marking the model installed.
    from transformers import AutoTokenizer,AutoModelForCausalLM
    tokenizer=AutoTokenizer.from_pretrained(MODEL,local_files_only=True,trust_remote_code=False)
    model=AutoModelForCausalLM.from_pretrained(MODEL,local_files_only=True,trust_remote_code=False)
    (MODEL/'installed.json').write_text(json.dumps({'model':'Qwen/Qwen3-0.6B','source':'pretrained','license':'Apache-2.0','trained_by_this_app':False}))

def script():
    import torch
    from transformers import AutoTokenizer,AutoModelForCausalLM
    body=json.loads(sys.stdin.read())
    torch.set_num_threads(max(1,min(8,(os.cpu_count() or 2)//2)))
    tokenizer=AutoTokenizer.from_pretrained(MODEL,local_files_only=True,trust_remote_code=False)
    model=AutoModelForCausalLM.from_pretrained(MODEL,local_files_only=True,trust_remote_code=False,dtype=torch.float32)
    language='Urdu' if body['language']=='ur' else 'English'
    prompt=f"Write a complete {body['duration']}-second motivational video script in {language}. Use an original fictional character and exactly three scenes. For each scene give duration, concise narration, visible character action, camera shot, lighting and continuity notes. End with a memorable line. Keep narration to about {round(body['duration']*2)} words total. Do not include explanations. Brief: {body['brief']}"
    generation={}
    if body.get('format')=='scenes':
        # LMFE 0.11 imports this class from the pre-v5 Transformers module.
        # Preserve its expected import alias without changing installed files.
        import importlib
        from transformers import PreTrainedTokenizerBase
        legacy=importlib.import_module('transformers.tokenization_utils')
        if not hasattr(legacy,'PreTrainedTokenizerBase'):legacy.PreTrainedTokenizerBase=PreTrainedTokenizerBase
        from lmformatenforcer import JsonSchemaParser
        from lmformatenforcer.integrations.transformers import build_transformers_prefix_allowed_tokens_fn
        scene={'type':'object','properties':{'narration':{'type':'string','minLength':5,'maxLength':75},'prompt':{'type':'string','minLength':10,'maxLength':300}},'required':['narration','prompt'],'additionalProperties':False}
        schema={'type':'object','properties':{'scenes':{'type':'array','items':scene,'minItems':3,'maxItems':3}},'required':['scenes'],'additionalProperties':False}
        generation['prefix_allowed_tokens_fn']=build_transformers_prefix_allowed_tokens_fn(tokenizer,JsonSchemaParser(schema))
        prompt=f'Write exactly three scenes as JSON. Every scene has narration and prompt. Narration is an actual spoken line in {language}, about 8 words, not a description of a voiceover. Prompt is an English description of visible physical motion with camera and lighting. Keep the same original fictional character. Scene 1: difficulty, scene 2: action, scene 3: hopeful result. Brief: '+body['brief']
    text=tokenizer.apply_chat_template([{'role':'user','content':prompt}],tokenize=False,add_generation_prompt=True,enable_thinking=False)
    inputs=tokenizer(text,return_tensors='pt',truncation=True,max_length=4096)
    with torch.inference_mode():output=model.generate(**inputs,**generation,max_new_tokens=650,do_sample=True,temperature=.7,top_p=.8,top_k=20,repetition_penalty=1.15,pad_token_id=tokenizer.eos_token_id)
    result=tokenizer.decode(output[0][inputs.input_ids.shape[1]:],skip_special_tokens=True).strip()
    if not result:raise RuntimeError('Model returned no script')
    print(json.dumps({'script':result,'model':'Qwen/Qwen3-0.6B','device':'cpu','source':'pretrained local weights','review_required':True},ensure_ascii=False))

if __name__=='__main__':
    if sys.argv[1]=='install':install()
    elif sys.argv[1]=='script':script()
    else:raise SystemExit('Unknown model operation')
