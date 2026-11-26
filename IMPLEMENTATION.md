# Workflow monitoring implementation

Reuse Next.js → NestJS gateway → Python checkpointed workers → SQLite. Keep generated assets on disk and credentials on the backend.

1. Add additive SQLite usage, quote, budget and execution-history tables. Record actual node transitions, timestamps and safe inputs/outputs. Reserve configured request ceilings before submissions; keep uncertain charges reserved.
2. Add expiring, single-use estimates bound to production options. Require approval before creation or regeneration. Fail closed when budgets/rates are missing. Distinguish provider-reported USD, unreported charges and application budget commitments.
3. Stream persisted state changes over SSE through NestJS, with reconnectable cursors and heartbeats. Use React Flow for pan, zoom, minimap and movable nodes. Show real logs, assets, timing and usage in a right-side inspector.
4. Instrument twelve meaningful stages. Research is local planning (no web-research claim), script review is structural validation, character preparation uses the existing brief, QA checks generated assets. Optional OpenAI scriptwriting requires a configured compatible model; xAI handles media, n8n configured platform delivery.
5. Preserve final approval/hash gating. Add draft, rejection and targeted regeneration into a new revision with retained parent assets/history. Preview regeneration cost and invalidate approval. Add cancellation at safe checkpoints.
6. Validate with mocked-provider tests covering quotes, limits, concurrency, SSE, history, selective invalidation and approval; run frontend builds. Never test with paid generation.

Billing limits are application-side submission controls based on administrator-entered ceilings. They cannot override upstream pricing or cancel charges for requests already accepted. Exact balances and unreported historical costs must remain unavailable.
