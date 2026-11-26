"""Offline component and latent-range checks. Does not replace model weights."""
import json
import sys
from pathlib import Path
import torch
from diffusers import AnimateDiffPipeline,MotionAdapter,EulerDiscreteScheduler
from safetensors.torch import load_file

root=Path(__file__).resolve().parents[1]
output=root/'data/diagnostics/motion';output.mkdir(parents=True,exist_ok=True)
torch.set_num_threads(8)
adapter=MotionAdapter();adapter.load_state_dict(load_file(str(root/'data/models/animatediff-lightning/animatediff_lightning_4step_diffusers.safetensors')))
pipe=AnimateDiffPipeline.from_pretrained(root/'data/models/sd15',motion_adapter=adapter,dtype=torch.float32,variant='fp16',local_files_only=True).to('cpu')
pipe.scheduler=EulerDiscreteScheduler.from_config(pipe.scheduler.config,timestep_spacing='trailing',beta_schedule='linear')
pipe.enable_attention_slicing('auto');pipe.vae.enable_slicing()
report={'dtypes':{key:str(getattr(pipe,key).dtype) for key in ['unet','vae','text_encoder']},'vae_scaling':pipe.vae.config.scaling_factor,'scheduler':dict(pipe.scheduler.config),'steps':[]}
def callback(pipeline,index,timestep,values):
    value=values['latents'].float();report['steps'].append({'index':index,'timestep':float(timestep),'std':float(value.std()),'min':float(value.min()),'max':float(value.max())});return values
with torch.inference_mode():
    result=pipe(prompt='A realistic photograph of an adult man walking in a quiet park in daylight, natural colours',width=128,height=128,num_frames=8,num_inference_steps=4,guidance_scale=1.0,generator=torch.Generator().manual_seed(42),callback_on_step_end=callback)
for i,frame in enumerate(result.frames[0]):frame.save(output/f'{i:03}.png')
import numpy as np
pixels=np.asarray(result.frames[0][0]);report['clipped_channel_fraction']=float(((pixels<=1)|(pixels>=254)).mean())
(output/'report.json').write_text(json.dumps(report,indent=2,default=str))
print(json.dumps(report,default=str))
