# n8n integration

The JSON files are importable inactive workflows, not a running n8n installation. They have not been executed against a live account. Docker is installed on this machine, but its daemon was stopped during development. Start Docker Desktop before these commands.

## Shared Docker network

1. Copy `.env.example` to `.env` and enter the XAI_API_KEY and xAI model settings locally.
2. Generate a long random `AUTOMATION_TOKEN` and save it in `.env`. Use the same value in n8n Header Auth credentials, with header name `X-Automation-Token`.
3. In `.env` set:

```dotenv
AGENT_URL=http://127.0.0.1:8000
N8N_PUBLISH_WEBHOOK=http://n8n:5678/webhook/roshni-publish
```

4. From the project root run `docker compose up -d --build`. The agent and n8n run on a private Docker network. Agent data is mounted from `./data`; n8n credentials and workflows persist in the `n8n_data` volume.
5. Run `npm.cmd run dev` for the dashboard and NestJS gateway. `AGENT_URL` prevents the launcher from starting a second local Python agent.
6. Open http://127.0.0.1:5678, create the n8n owner account, and import both JSON workflows.
7. Select the Header Auth credential on each webhook and each request to the agent. Never send that credential to Google requests.

Do not run the local Python agent and Docker agent against the same database simultaneously. Stop the local app before moving to Docker. n8n secure cookies are disabled only for the loopback HTTP development endpoint; use HTTPS and secure cookies before remote deployment.

## Production workflow

Activate `roshni-production`. Its production webhook accepts:

```json
{"topic":"A young person who keeps trying after failure", "duration":45, "confirm_paid":true}
```

Send `X-Automation-Token`. A successful webhook response acknowledges the n8n execution; check its execution and the dashboard for the actual job result. This submits a real billable generation job.

## YouTube publisher

1. Enable YouTube Data API in your Google project. Configure an OAuth client and authorized redirect URI as displayed by n8n.
2. Create a generic OAuth2 credential in n8n with authorization-code grant:
   - Authorization URL: `https://accounts.google.com/o/oauth2/v2/auth`
   - Token URL: `https://oauth2.googleapis.com/token`
   - Scope: `https://www.googleapis.com/auth/youtube.upload`
   - Authentication: body; request offline access and consent to obtain refresh tokens.
3. Select that OAuth2 credential on **Create upload session** and **Upload MP4 to YouTube**. Select the shared Header Auth credential on the agent download and receipt requests, and on the webhook.
4. The workflow initializes a resumable session, downloads the approved binary, uploads it and records the actual returned YouTube video ID. Failed executions produce no fake receipt. Uploading is not the same as YouTube finishing media processing.
5. The workflow uses `privacyStatus: private` and declares synthetic media. Test a private upload first. Change privacy to public in n8n only when ready; account/API-project restrictions may limit visibility.
6. Activate the workflow and set `PUBLISH_PLATFORMS=YouTube` in `.env`, then restart the agent. Approve and schedule a rendered video in the dashboard.

Do not automatically rerun an uncertain upload execution: inspect the channel and n8n execution first. The payload includes an idempotency key, but the supplied n8n workflow does not implement a distributed idempotency ledger or resumable chunk recovery. The local scheduler dispatches once; production deployment should add a durable publisher ledger before enabling automated retries.

Other platforms require their own OAuth/account permissions, documented publishers and receipt callbacks. Instagram may require publicly reachable media URLs, which loopback URLs do not provide. They are not enabled by default.

## References

- [n8n Docker Compose](https://docs.n8n.io/deploy/host-n8n/install-options/install-using-docker-compose.md)
- [n8n HTTP Request node](https://docs.n8n.io/integrations/builtin/core-nodes/n8n-nodes-base.httprequest/)
- [YouTube resumable upload protocol](https://developers.google.com/youtube/data/guides/using_resumable_upload_protocol)

Regenerate workflow files with `python scripts/create-n8n-workflows.py` after editing their source. Do not overwrite credential-configured copies exported from n8n.
