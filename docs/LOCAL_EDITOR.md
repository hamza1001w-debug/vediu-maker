# Local video editor and character models

The Editor tab is independent of paid generation. Restart the development stack after updating source: stop the existing terminal process with Ctrl+C, then run `npm.cmd run dev` in D:\Automation.

## Edit footage

1. Open **Video editor → Timeline → New edit**.
2. Upload MP4/MOV/WebM, PNG/JPG, or audio; alternatively import an existing rendered production. Files upload in chunks (512 MB maximum per file).
3. Add visuals to the timeline. Set source start, timeline length, playback speed, source volume, and fill/crop or fit/black bars. Split at the playhead or move clips earlier/later.
4. Add your song with **Use music**. Set timeline start, song offset and volume. Music loops; clip audio and music are mixed during export.
5. Save the project. Export MP4 locally, then open **Exports** to play/download it. Originals and earlier exports stay intact.

Data lives under `data/editor/<project-id>`. Rendering uses FFmpeg on CPU; generated exports are validated by decoding before they become visible. One local editor job runs at a time. Interrupted model jobs keep their ComfyUI prompt ID so reconnecting does not submit a duplicate. No cancellation API is currently implemented. This is a focused editor, not the full CapCut feature set: no multi-layer compositing, text overlays, effects marketplace or keyframe UI yet.

## Your local model

ComfyUI must run at `http://127.0.0.1:8188`. Install model weights that match your hardware and intended workflow, following their license. The detected Windows adapter is AMD Radeon integrated graphics; dedicated VRAM and model compatibility were not established. No model weights have been installed and no training has been run.

In **Local model**, import a workflow exported in **API format**, then map the positive prompt input and any reference-image or reference-video filename inputs using the displayed binding JSON example. Node IDs depend on your actual workflow. Selecting five reference images does not automatically make a model use them: the workflow needs compatible reference-conditioning nodes and a binding for each image. Local outputs are copied into the project's media library and can be added to a timeline.

Only loopback ComfyUI is contacted. Known API/cloud nodes are rejected. Use trusted local workflows and custom nodes: arbitrary custom-node Python code is outside this application's control. No API key is forwarded to ComfyUI. Image and video references up to 64 MB each can be transferred through ComfyUI's upload endpoint and bound to a loader filename input. Video-to-video requires a compatible local loader and model workflow; this has not been tested against an installed model.

Official runtime API: https://github.com/Comfy-Org/docs/blob/main/development/comfyui-server/comms_routes.mdx

## Character dataset and real image LoRA training

Select references in **Character & dataset**, give each a useful caption, confirm ownership/permission and export the ZIP. It contains originals, SHA256 hashes, captions and metadata.jsonl. External LLM datasets are unnecessary for character-image LoRA and have not been bundled. A language model, image generator and motion generator require separate datasets/trainers.

Use varied, high-quality images of the same original character. Remove near-duplicates, bad faces, watermarks, and inconsistent identities. Hold out different source images for evaluation. Five references can test a pipeline but do not guarantee a professional model.

`scripts/train-character.py` launches the official installed Diffusers image LoRA trainer against an installed local Stable Diffusion 1.x/2.x base. It disables hub downloads and telemetry reporting, requires a compatible CUDA GPU, validates the dataset and refuses to overwrite an output directory. This trainer is not compatible with every image architecture and does not train video models. Install dependencies from the official trainer requirements in a separate training environment, not the production service environment.

Example, after extracting your dataset and installing prerequisites on a compatible GPU machine:

```powershell
python scripts/train-character.py --dataset D:\Training\ayaan-dataset --diffusers-source D:\Training\diffusers --base-model D:\Models\stable-diffusion-local --output D:\Training\ayaan-lora-v1 --steps 500
```

Copy the resulting LoRA into the compatible ComfyUI model folder and test identity on held-out poses and lighting before production. Training settings are a starting point, not a quality guarantee. The launcher stops on this machine if CUDA is unavailable; no paid GPU job is created.

Official trainer guidance: https://huggingface.co/docs/diffusers/training/lora

## Current verification

Automated tests cover upload offsets, path validation, rights/caption requirements, dataset integrity, invalid timeline values, and an actual FFmpeg image timeline with uploaded audio. Local-model inference and training cannot be verified until a compatible runtime and model are installed.
