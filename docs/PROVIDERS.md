# Active provider: xAI

All generation uses `XAI_API_KEY`. No OpenAI endpoint is called.

- Scripts: `POST https://api.x.ai/v1/chat/completions`; strict JSON schema with exactly three Urdu scenes. Default `grok-4.7`; capped at 2,500 output tokens. Incomplete/refused responses block later generation.
- Voice: `POST https://api.x.ai/v1/tts`; default voice `rex`, MP3, `language: auto`. Urdu is not on the guaranteed language list; review pronunciation. No hidden provider fallback.
- Images: `POST https://api.x.ai/v1/images/generations`; `grok-imagine-image-2.0`, one image per scene, 1k, 9:16, base64 output. Supports JPEG/PNG and writes files atomically.
- Rendering: local FFmpeg camera animation, measured narration duration, phrase captions, vertical H.264/AAC MP4.
- Publishing: existing authenticated n8n webhook and platform receipt contracts.

No paid requests have been made to validate account permissions. Unit tests mock upstream responses; FFmpeg integration tests encode real temporary MP4 files. Request-count controls do not impose a provider-side dollar cap.

Official sources:

- https://docs.x.ai/developers/model-capabilities/text/structured-outputs
- https://docs.x.ai/developers/model-capabilities/images/generation
- https://docs.x.ai/developers/model-capabilities/audio/text-to-speech

## Parallel optional pipeline

`workflow.py` orchestrates checkpointed visual and voice tasks with two concurrent workers. English TTS uses `language: en`; Urdu uses `auto` and remains experimental. Image sets skip TTS and rendering. Subtitle-off output skips the subtitle filter. Motion mode submits to `/v1/videos/generations` using `grok-imagine-video-1.5-lite`, saves request IDs, polls results, then downloads clips. Resume reuses known IDs and never silently switches providers. Optional translation uses one additional structured-output text request. Tests mock all provider responses; live motion generation has not been account-validated.

Video API documentation: https://docs.x.ai/developers/model-capabilities/video/generation
