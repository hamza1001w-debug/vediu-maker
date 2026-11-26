# Built-in local models

The application can now run its own local inference workers, without a separate model-server URL. An external model server remains an advanced option. No OpenAI/xAI key or paid budget calculation is used by built-in workers.

## Installed profiles

- Script: Qwen/Qwen3-0.6B, a small pretrained Apache-2.0 model running on CPU. Constrained JSON decoding validates three scene records. Small-model wording and factual quality need human review; formatting validation is not an artistic guarantee.
- CPU draft motion: SD1.5 with ByteDance AnimateDiff-Lightning's 4-step temporal adapter. This generates changing frames, not an animated still image. It is a **draft**, not a professional high-resolution model: 256×384 source, 16 generated frames per scene, three scenes over 15 seconds, exported at 720×1280 with repeated frames to reach 30 fps. Low frame density, visual artifacts and inconsistent character identity are expected limitations. Native 30 fps action is not claimed.
- Voice: installed Windows offline English speech (David/Zira on the inspected machine), not a newly trained voice model or voice clone. Urdu narration is unavailable in this profile; disable voice for Urdu or configure an appropriate external local backend.

These are existing pretrained weights installed on your machine. No foundation model has been created or trained from scratch. A captioned character dataset and separate image LoRA training launcher remain available in Editor. The CPU draft profile does not condition on character reference images yet; use the compatible ComfyUI reference workflow for that.

## Use

Restart the development stack once after code changes with `npm.cmd run dev`. In New production, choose **My own backend / local models**. With no external connection configured, the built-in workers are selected automatically. When weights are absent, use **Install built-in script + CPU draft motion models**; model downloads total several GB and consume bandwidth/disk/electricity, not API credits. Interrupted downloads resume through the model hub cache.

Enter a brief, choose 15 seconds, then generate the CPU draft. English voice and optional subtitles can be selected. **Write script locally** works independently once the small script model is installed. Generated drafts and MP4s appear in Editor → Exports. Failed jobs preserve scripts and completed scenes and offer a local resume action.

The inspected machine has about 15 GB RAM and AMD integrated graphics. CPU inference may take many minutes per scene and can fail on memory pressure. One editor job runs at a time. This hardware profile is deliberately limited; it cannot promise professional realistic motion or full character consistency.

The model environment is isolated under `.venv-models`; production remains in `.venv`. Weights live in `data/models`. Setup logs are `data/models/setup.log`; per-scene inference logs are inside the Editor project. Inference uses local files only, disables hub telemetry, and does not download replacement models or call cloud generation when a model fails. Model downloads contact the model hub during setup only.

Installed dependency versions are recorded in `services/agents/requirements-models.lock`. Logs and manifests describe pretrained provenance. Review the model licenses before commercial distribution:

- Qwen model card and license: https://huggingface.co/Qwen/Qwen3-0.6B
- Motion model card and CreativeML Open RAIL-M terms: https://huggingface.co/ByteDance/AnimateDiff-Lightning
- Base model: https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5

CPU draft inference is a practical local test profile. Professional production still requires a stronger verified video model, appropriate GPU resources and editorial review.
