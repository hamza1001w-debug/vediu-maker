# Production monitoring and cost controls

Restart the entire application with `npm.cmd run dev` after this upgrade. The engine version is now 4. Existing generated assets remain on disk; existing SQLite tables are preserved and new tables are added automatically. No paid calls are made by migration or by opening the dashboard.

## Setup

1. Open **Usage & budgets → Configure limits & estimates**. Enter positive daily, monthly and per-production USD limits. These are application controls, not provider balances.
2. Enter a request ceiling for each configured model used by the selected production. Keys use `provider:model`, such as `xAI:<XAI_SCRIPT_MODEL>` and `OpenAI:<OPENAI_SCRIPT_MODEL>`. Values use `{ "request_ceiling_usd": <your conservative USD ceiling> }`. Use the actual IDs shown in the settings form and verify ceilings against your provider agreement. No rates or balances are fabricated or automatically guessed. Optionally append `:economy`, `:standard` or `:high` to a model rate key to configure a quality-specific ceiling; otherwise the model ceiling applies to every quality.
3. Keep keys in `.env`. For optional OpenAI scripts, configure `OPENAI_API_KEY` and `OPENAI_SCRIPT_MODEL`, using a model that supports Chat Completions structured output. xAI continues to generate the images, video clips and narration. Meta delivery is available only through configured n8n platform workflows; there is no direct Meta generation integration.
4. Select **New production**. Choose duration, 1–6 scenes, language, output, script provider and optional features. Choose economy (480p video / 1K images), standard (720p / 1K) or high (1080p / 2K). High video requires an Imagine 1.5 model. Choose from backend-allowed model lists; provider access remains account-dependent. Review the automatically refreshed estimate and select **Approve & Start Generation**.

## Real-time workflow

The browser receives persisted production snapshots over SSE (`/api/events`) through the NestJS gateway. Reconnection sends the current snapshot with a database event cursor; the inspector loads persisted execution history. A fallback fetch runs only when SSE is unavailable. No simulated logs or progress percentages are used.

The twelve displayed stages are: idea, planning, scriptwriting, script validation, character preparation, visuals, voiceover, assembly, captions, technical QA, human review and publishing. Planning is local, not web research. Script validation checks structure rather than running a separate editorial LLM. Character preparation reuses a shared fictional brief, not a separate generated reference-image identity system. Translation is an optional child pass. Captions are produced within local assembly and can run concurrently with it.

Drag nodes to rearrange the inspection canvas. Pan, zoom, use the minimap, select an agent, expand the inspector, copy outputs and inspect actual task errors and assets. Canvas layout changes are visual only and do not rewrite execution dependencies.

Pause/cancel take effect at safe checkpoints. Already accepted requests can finish and be charged. Their assets and usage are retained. An in-flight worker cannot erase a user pause/cancel with a later checkpoint. Provider requests with uncertain submission status require manual reconciliation rather than automatic rebuying.

## Usage accounting

Every instrumented paid submission reserves the configured model ceiling in a SQLite writer transaction before the network call. Both global spending limits and the approved execution allocation are checked. Parallel workers cannot reserve the same remaining allocation twice. Unreported, failed or uncertain requests retain their reservation. xAI `usage.cost_in_usd_ticks` is converted at 10^10 ticks per USD. Input/output tokens and credits are stored only if actually reported. Binary TTS responses may not report monetary usage. OpenAI token counts are tracked, but finalized monetary charges are not inferred from them.

Provider balances remain unavailable. Application commitments are not provider invoices. Ceilings cannot force an upstream API to bill less: actual provider charges may exceed the configured estimate, blocking subsequent paid submissions. Daily/monthly totals use UTC. Historical calls made before this instrumentation are unavailable, not zero-cost. Summary totals query all usage; the request ledger displays the latest 1,000 entries and the inspector the latest 300 execution events.

## Human review and regeneration

Video generation stops for human review. The library includes final MP4 playback, full narration, individual voice files, scene assets, captions, technical QA results, estimated/reported usage, notes and editable shared publishing metadata. Approve, request changes, save as draft or reject. Technical QA is limited to measurable file/output properties; it does not claim aesthetic, factual, rights or pronunciation approval.

Selective regeneration creates a new revision and requires a new estimate approval. Choose specific visuals or voice scenes, all script/downstream steps, or local captions/editing. Unselected source assets are copied without paid resubmission. The original revision, original assets and its billing records are preserved. Approval, scheduling and final outputs are invalidated in the new revision. Empty scene selection means all scenes. Review notes are retained as history; script regeneration generates a fresh script from the original brief rather than automatically interpreting notes as an editing prompt.

Publishing still requires human approval, a hash of the reviewed MP4, a future schedule, configured platform credentials and actual external platform receipts. Opening the dashboard, saving a draft and requesting changes never publish content.

## Validation

- `npm.cmd run typecheck --workspaces --if-present`
- `node scripts/test-monitor.cjs`
- `npm.cmd test` (uses the project virtual environment and includes FFmpeg integration tests when available)
- `npm.cmd run build --workspaces --if-present`

Provider integration tests mock network boundaries; no paid generation is used for validation.

Implementation references: [React Flow](https://reactflow.dev/api-reference/react-flow), [OpenAI Chat Completions](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create), [xAI cost tracking](https://docs.x.ai/developers/cost-tracking).
