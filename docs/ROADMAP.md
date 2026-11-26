Implemented update: image-only exports; generated-motion or animated-image MP4; English/Urdu; optional translation, voice and subtitles; bounded two-worker scene execution and eight-node dashboard.

Active provider is xAI using XAI_API_KEY. See README.md for current setup and credit controls.

# Current implementation and remaining work

## Implemented

- Dark workflow canvas dashboard inspired by the supplied reference, responsive navigation, node inspection, live job polling, production library, actual video player/download, approval and scheduling.
- NestJS gateway, ranged media delivery and Python worker with SQLite persistence.
- xAI structured Urdu scripts, experimental auto-detected narration, xAI portrait images and FFmpeg zoom/pan animation, FFmpeg vertical encoding with audio and Urdu captions.
- Failure recovery, explicit handling of uncertain submissions, per-scene saved requests and media, approved-media hashing.
- n8n Docker Compose setup and importable production/YouTube publisher workflows. Actual external receipts gate published state.
- Reviewed live script JSONL export.

## Requires user accounts or external setup

- xAI key, script/image/voice account access and billing.
- Running Docker engine and n8n credential setup.
- Google OAuth/account setup and live validation of the YouTube publishing workflow.
- Exact Muse product URL/API documentation.

## Not implemented

- Facebook, Instagram and TikTok publishing workflows; their platform permissions and media transport must be configured and validated separately.
- Reference-image character identity lock, word-aligned subtitles, licensed music mixing and analytics collection.
- PostgreSQL migration, Redis/BullMQ orchestration, distributed leases and publication idempotency ledger.
- Authentication for remote dashboard use, production HTTPS/deployment, managed backup and monitoring.
- Fine-tuning job upload/submission and model evaluation. Python orchestration and dataset exports do not themselves train a model.

No mock providers are available in the production path. Earlier mock database rows are retained but hidden from live jobs and exports. Unit tests alone use isolated provider fixtures, and the media integration test uses temporary synthetic sources.
