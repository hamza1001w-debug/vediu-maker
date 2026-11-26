# Roshniflow ? xAI workspace

The active production pipeline uses **XAI_API_KEY only** for scripts, images and speech. It makes no OpenAI API calls. Older OpenAI productions remain visible for history but cannot resume into xAI; create a new video after restarting.

## Start

Edit `.env` locally:

```dotenv
XAI_API_KEY=your_full_secret_key
XAI_SCRIPT_MODEL=grok-4.7
XAI_IMAGE_MODEL=grok-imagine-image-2.0
XAI_VOICE=rex
```

Keep your existing automation token and n8n webhook. Legacy `OPENAI_*` variables are ignored. Restart the existing app terminal with Ctrl+C, then run:

```powershell
npm.cmd run dev
```

Open http://127.0.0.1:3000 ? Create video. Use **a new production**, not an old failed OpenAI job. Presence of a key does not verify access or credits; account errors appear on the production.

## Credit controls

- Default target: 30 seconds.
- Exactly three visual tasks: 1k images, or explicitly selected generated motion clips. Motion mode costs more credits.
- One script request capped at 2,500 output tokens; optional translation adds one text request. Voice-off and images-only skip all speech calls.
- One active production at a time; independent visual and voice tasks execute through a shared pool of two workers. Checkpoints use a lock to avoid losing parallel updates.
- Each new run requires paid-call confirmation.
- Completed images/audio are reused on resume. Uncertain requests are blocked instead of automatically retried.
- No paid API calls were made during implementation or automated tests.

These controls limit request counts; they are not a dollar spending cap. Actual charges depend on your selected models and xAI pricing. Live model access and billing still need to be verified in your account.

## Output and voice limitation

Choose image-only downloads (individual images plus ZIP), animated-image MP4, or xAI-generated motion MP4. Voice and subtitles are independent optional choices. Select Urdu or English; the voice language follows that selection. Urdu translation is an optional extra node that translates an English draft before narration. FFmpeg runs locally. Generated motion is three clips of up to 15 seconds each; longer targets retime the motion clip to the scene length instead of padding with a long freeze frame. Identity consistency is prompt-based; exact face matching and lip-sync are not guaranteed.

xAI does not list Urdu among its guaranteed TTS languages. The app sends original Urdu text using `language: auto`; pronunciation and language accuracy are experimental and need review. It never silently falls back to OpenAI. A failed narration blocks the production and reports the error.

## Persistence, approval and publishing

SQLite jobs: `data/studio.sqlite3`. Finished videos: `data/media/<id>/final.mp4`. The dashboard offers playback/download after rendering. Review and approve the actual MP4 before scheduling. Approval hashes the file, and publication is blocked if it changes.

The n8n webhook is preserved. Importable workflows in `automation/n8n` now submit `provider: XAI`. See [n8n setup](automation/n8n/README.md). n8n Cloud cannot fetch loopback media URLs; it needs a reachable authenticated media endpoint. YouTube is the supplied publisher workflow; Facebook/Instagram/TikTok publishing remain separate work. No publication is marked complete until an authenticated receipt contains an external ID.

## Install and verify

Node.js 22+, Python 3.11+:

```powershell
npm.cmd install
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r services\agents\requirements.txt
npm.cmd test
npm.cmd run build
```

Keep the app local: the dashboard has no user authentication. Docker endpoints require the automation token. Tests use isolated fixtures and temporary synthetic media; no production samples or paid API calls are used.

[Provider contracts](docs/PROVIDERS.md) ? [Roadmap](docs/ROADMAP.md)

## Creation options and agent graph

The canvas shows Story, Translation, Visuals, Voice, Subtitles, Editing, Review and Publishing nodes. The Visuals and Voice nodes each contain independent per-scene tasks; two can make progress simultaneously. Optional nodes are marked skipped. Editing waits for required inputs. Node status and failures are stored in SQLite and survive restart.

The create endpoint accepts:

```json
{"topic":"A story of hope","duration":30,"provider":"XAI","confirm_paid":true,"output":"video","visual_mode":"animated_images","language":"en","translate":false,"voice":true,"subtitles":false}
```

- `output`: `video` or `images`.
- `visual_mode`: `animated_images` or `generated_video`.
- `language`: `ur` or `en`.
- `translate`: optional English draft ? Urdu translation; disabled in the English UI.
- `voice` and `subtitles`: independent booleans, automatically disabled for images-only output.

Image-only output is downloaded from the library and is not sent through the video publisher. Existing jobs keep their original assets and default settings. No existing paid production was regenerated during this update.

## Data protection and outdated engine checks

Before starting a new paid production, the database is snapshotted under `data/backups`. If backup fails, generation stops before API requests. Original paid images and narration stay in their job folder and are reused on retry.

The dashboard blocks new paid requests when the connected backend does not report workflow version 3 or needs a restart. The current backend fingerprints its Python sources at startup and rejects mutations with HTTP 409 if those files change until it is restarted. Stop the old terminal with Ctrl+C and run `npm.cmd run dev` again after code updates.

For a failed production whose assets are complete, **Render saved assets ? no API charges** uses only local FFmpeg and never starts the provider workflow. The CLI equivalent is `python scripts/recover-render.py <production-id>` using the project virtual environment. No key is required for local recovery. API failures can still happen; these safeguards preserve completed work rather than promise that every external service request will succeed.

## Real motion default

New video productions now default to **Real motion video - xAI**. The script/director prompts request character actions, gestures and tracking shots, and the visual agent uses `/v1/videos/generations`, not image generation. The editor prefers actual clips and retimes them to the scene duration. Animated still images remain a separate lower-cost option. Existing jobs retain their original mode and are not regenerated automatically. Live video generation still requires account access and consumes credits; tests make no paid calls.

## Production quality and CPU rendering

See [quality audit](docs/QUALITY_AUDIT.md) for the reviewed gaps and practical limitations. New productions include a Director?s workbook, character bible, per-shot directions, pacing checks, original-asset fingerprints, and downloadable production/technical reports.

Local cuts encode in parallel using a bounded CPU allocation, with audio normalization, reusable cut signatures and atomic final output replacement. Delivery checks decode the video and inspect format/audio; generated-motion clips also receive sampled-frame motion diagnostics. These technical checks do not replace artistic, facial-consistency, Urdu-pronunciation or caption review.

No extra paid agent calls were added. Richer script output and visual prompts can consume more tokens; existing estimates and budget approvals still apply. Your saved paid assets are not regenerated during this update.
