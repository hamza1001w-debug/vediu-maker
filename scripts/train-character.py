"""Launch real offline image LoRA training using an installed Diffusers trainer.

No models, packages or third-party datasets are downloaded by this command.
Video LoRA is a separate, architecture-specific training process.
"""
import argparse
import json
import os
from pathlib import Path
import subprocess
import sys

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dataset',required=True,help='Extracted editor dataset ZIP folder (image references only)')
    parser.add_argument('--diffusers-source',required=True,help='Trusted local clone of huggingface/diffusers')
    parser.add_argument('--base-model',required=True,help='Installed local Stable Diffusion 1.x/2.x Diffusers model folder')
    parser.add_argument('--output',required=True,help='New output directory for trained LoRA weights')
    parser.add_argument('--steps',type=int,default=500)
    parser.add_argument('--rank',type=int,default=8)
    parser.add_argument('--seed',type=int,default=42)
    args=parser.parse_args()
    dataset=Path(args.dataset).resolve();base=Path(args.base_model).resolve();output=Path(args.output).resolve()
    trainer=Path(args.diffusers_source).resolve()/'examples/text_to_image/train_text_to_image_lora.py'
    if not trainer.is_file():parser.error('Official Diffusers image LoRA trainer was not found')
    if not (base/'model_index.json').is_file():parser.error('Choose an installed local Diffusers base model; model IDs/automatic downloads are disabled')
    if output.exists():parser.error('Choose a new output directory; existing weights are never overwritten')
    if not 1<=args.steps<=100000 or not 1<=args.rank<=128:parser.error('Invalid training steps or rank')
    metadata=dataset/'metadata.jsonl'
    if not metadata.is_file():parser.error('Dataset metadata.jsonl not found')
    rows=[json.loads(line) for line in metadata.read_text(encoding='utf-8').splitlines() if line.strip()]
    if len(rows)<5:parser.error('Prepare at least five captioned character images; use varied lighting and angles, and hold out separate validation images')
    for row in rows:
        path=(dataset/row['file_name']).resolve()
        if dataset not in path.parents or not path.is_file():parser.error('Invalid dataset asset path')
        if row.get('media_type')!='image':parser.error('This trainer accepts images only. Prepare a separate image dataset; video LoRA needs its own trainer')
        if not row.get('text','').strip():parser.error('Every training image needs a caption')
    try:
        import torch
    except ImportError:parser.error('Install the selected Diffusers trainer requirements and a compatible PyTorch build first')
    if not torch.cuda.is_available():parser.error('No CUDA GPU available for this trainer. Your editor still works on CPU. Train on a compatible GPU machine and copy the LoRA back; no cloud job was submitted')
    environment={**os.environ,'HF_HUB_OFFLINE':'1','HF_DATASETS_OFFLINE':'1','WANDB_DISABLED':'true'}
    command=[sys.executable,str(trainer),'--pretrained_model_name_or_path',str(base),'--train_data_dir',str(dataset),'--image_column','image','--caption_column','text','--output_dir',str(output),'--resolution','512','--train_batch_size','1','--gradient_accumulation_steps','4','--gradient_checkpointing','--max_train_steps',str(args.steps),'--rank',str(args.rank),'--learning_rate','0.0001','--lr_scheduler','constant','--lr_warmup_steps','0','--seed',str(args.seed),'--checkpointing_steps','100','--report_to','none']
    print('Starting local image LoRA training. This consumes GPU time and writes new weights; it does not train a video foundation model.')
    return subprocess.call(command,env=environment)

if __name__=='__main__':sys.exit(main())
