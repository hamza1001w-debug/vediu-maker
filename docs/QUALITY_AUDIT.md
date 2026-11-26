# Production quality audit

## Findings from the supplied story and current implementation

| Gap | Consequence | Implemented improvement |
| --- | --- | --- |
| The example names Haroon, while the project character is Ayaan. | Identity can drift between script and prompts. | Pass the character name explicitly to scriptwriting; record a shared character bible and continuity rules. |
| Scenes repeat general cinematic instructions and stack camera moves. | Video models receive competing shot directions. | Request structured shot size, one camera move, principal action, location, lighting, emotion and continuity for each scene. |
| Story checks previously only validated nonempty fields. | Pacing and production readiness are unclear. | Local narration word targets, per-scene time budgets, prompt completeness checks and visible editorial warnings. |
| Planning and character metadata were missing from older executions. | The canvas displayed Pending even when downstream assets existed. | New runs record real briefs; older unrecorded stages display Not recorded instead of implying completed work. |
| Final QA checked duration and size. | A corrupt or nearly static output could pass. | Full decode, portrait dimensions, H.264/audio checks and sampled-frame motion diagnostics before final delivery. |
| Serial scene encoding and repeat encodes. | Local editing wastes available CPU and time. | CPU-aware parallel cuts, per-worker thread limits, reusable cut signatures and stream-copy assembly when no captions need burning. |
| A final output could be overwritten before validation. | A failed rerender could damage the previous final. | Render to a temporary final file; replace the previous final only after validation. |

## New production artifacts

- `production-plan.json`: concept, delivery requirements, character bible, shot plans, director details and local editorial review.
- `asset-manifest.json`: SHA-256 and size of original images/video/audio assets.
- `render-report.json`: CPU allocation, reused cuts, local elapsed time and measurable delivery QA.
- The library's **Director’s workbook** displays this information and offers JSON downloads.

These artifacts are created for new executions. Existing paid media is not regenerated automatically. Missing direction fields in a legacy plan are filled from clearly identified local defaults, not represented as provider-generated analysis.

## Resources and credit behavior

The detected machine has 16 logical CPU cores. Default local rendering uses three concurrent cuts with five CPU threads each, leaving capacity for the app and operating system. Override with `LOCAL_RENDER_WORKERS` and `FFMPEG_THREADS`; allocation remains bounded by detected cores. API concurrency remains two. More CPU improves local encoding throughput; it does not improve remote xAI generation by itself.

No extra paid research or review call was added. Structured script output is richer and has a scene-dependent maximum of 6,000 output tokens, so script requests and longer visual prompts may cost more than earlier minimal prompts. Existing approval, quotes, request ceilings and application budgets still apply. Development tests use provider mocks and temporary media only.

## Remaining quality limits

- Prompt-based identity guidance is not reference-image conditioning; exact facial consistency is not guaranteed.
- Motion samples detect identical sampled frames, not every visual artifact or performance problem.
- Caption timing remains phrase-level estimates, not word-aligned transcription.
- Audio is normalized locally, but Urdu pronunciation still needs native-speaker review.
- Background music, sound design and reference-image identity locking are not implemented. No unlicensed music is silently added.
- No external factual research is performed for fictional motivational stories.
- Professional artistic quality cannot be certified by technical checks. Review the actual output before publishing.

## Use

Restart the existing app after source changes. Create a new production, approve its estimate, and inspect its planning, shot details and QA in the workflow/library. Use **High** only when you approve its additional provider cost and longer local render time. Do not regenerate existing paid assets merely to populate the new metadata.
