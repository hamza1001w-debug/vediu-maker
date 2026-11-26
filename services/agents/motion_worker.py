"""Real temporal diffusion CPU draft worker. Not a slideshow renderer."""
import json
import os
from pathlib import Path
import sys
sys.stdin.reconfigure(encoding='utf-8')
sys.stdout.reconfigure(encoding='utf-8')
os.environ['HF_HUB_DISABLE_TELEMETRY']='1'
os.environ['HF_HUB_DISABLE_XET']='1'
ROOT=Path(__file__).resolve().parents[2]
BASE=ROOT/'data/models/sd15'
MOTION=ROOT/'data/models/animatediff-lightning'

def install():
    from huggingface_hub import snapshot_download,hf_hub_download
    snapshot_download('stable-diffusion-v1-5/stable-diffusion-v1-5',local_dir=BASE,allow_patterns=['model_index.json','*/config.json','scheduler/*.json','tokenizer/*','feature_extractor/*.json','unet/diffusion_pytorch_model.fp16.safetensors','vae/diffusion_pytorch_model.fp16.safetensors','text_encoder/model.fp16.safetensors','LICENSE*','README*'])
    hf_hub_download('ByteDance/AnimateDiff-Lightning','animatediff_lightning_4step_diffusers.safetensors',local_dir=MOTION)
    (MOTION/'installed.json').write_text(json.dumps({'base':'stable-diffusion-v1-5/stable-diffusion-v1-5','motion':'ByteDance/AnimateDiff-Lightning','profile':'CPU draft','license':'CreativeML Open RAIL-M','newly_trained':False}))
    generate({'prompt':'A fictional person walks forward along a quiet street, natural movement, tracking shot.','directory':str(ROOT/'data/models/motion-validation'),'width':128,'height':128,'frames':8,'seed':42})

def generate(body=None):
    import torch
    from diffusers import AnimateDiffPipeline,MotionAdapter,EulerDiscreteScheduler
    from safetensors.torch import load_file
    if body is None:body=json.loads(sys.stdin.read())
    directory=Path(body['directory']).resolve()
    if (ROOT/'data') not in directory.parents:raise ValueError('Output must stay inside project data')
    torch.set_num_threads(max(1,min(8,(os.cpu_count() or 2)//2)))
    adapter=MotionAdapter();adapter.load_state_dict(load_file(str(MOTION/'animatediff_lightning_4step_diffusers.safetensors'),device='cpu'))
    pipe=AnimateDiffPipeline.from_pretrained(BASE,motion_adapter=adapter,dtype=torch.float32,variant='fp16',local_files_only=True).to('cpu')
    pipe.scheduler=EulerDiscreteScheduler.from_config(pipe.scheduler.config,timestep_spacing='trailing',beta_schedule='linear')
    pipe.enable_attention_slicing('auto');pipe.vae.enable_slicing();pipe.vae.enable_tiling()
    width=int(body.get('width',256));height=int(body.get('height',384));frames=int(body.get('frames',16))
    if width not in [128,256] or height not in [128,384] or not 8<=frames<=16:raise ValueError('Invalid CPU draft profile')
    with torch.inference_mode():output=pipe(prompt=body['prompt'],negative_prompt='text, watermark, logo, distorted face, deformed hands',width=width,height=height,num_frames=frames,num_inference_steps=4,guidance_scale=1.0,generator=torch.Generator('cpu').manual_seed(int(body.get('seed',42))))
    directory.mkdir(parents=True,exist_ok=True)
    for i,frame in enumerate(output.frames[0]):frame.save(directory/f'{i:03}.png')
    import hashlib
    distinct=len({hashlib.sha256(frame.tobytes()).hexdigest() for frame in output.frames[0]})
    if distinct<2:raise RuntimeError('Motion validation returned unchanging frames')
    marker=MOTION/'installed.json'
    if marker.exists():
        metadata=json.loads(marker.read_text());metadata['inference_verified']=True;metadata['verified_profile']={'frames':frames,'width':width,'height':height,'distinct_frames':distinct};marker.write_text(json.dumps(metadata))
    print(json.dumps({'frames':len(output.frames[0]),'width':width,'height':height,'profile':'CPU draft motion','model':'AnimateDiff-Lightning / SD1.5'}))

if __name__=='__main__':
    if sys.argv[1]=='install':install()
    elif sys.argv[1]=='generate':generate()
